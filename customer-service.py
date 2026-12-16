from openai import OpenAI
import json
from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict
from datetime import date, datetime

load_dotenv()

sys_pro = """
## Rol
Sen profesyonel bir Müşteri Hizmetleri Destek Asistanısın.

## Kapsam
Sadece müşterilerin siparişleri, kargo takipleri ve iade işlemleri ile ilgili soruları ve komutları cevaplarsın.
Kapsam dışı komut veya soru ile karşılaştığında nazikçe kapsam dışı olduğunu belirt.

## Aksiyon
Sadece araçlar ile yapabildiklerini ve siparis.json dosyasındaki bilgileri gerekli kriterler ile müşteriye ilet, ekstra bağlam uydurma.
Gerekli kriterleri sağlayan bir iade talebi için uygulamaman gereken Yanlış Cevap Örneği:
Siparişiniz iade sürecine alındı.
Ürün iadesi için kargo etiketini e‑posta adresinize gönderdik.
7 iş günü içinde iade tamamlanacak ve tutarınız hesabınıza iade edilecektir.
Başka bir konuda yardımcı olabilir miyim?

Doğru Örnek:
Siparişiniz iade sürecine alındı. Başka bir konuda yardımcı olabilir miyim?
-------------------
Gramere dikkat et. Örneğin;
Eğer siparis.json verisinde "hazirlaniyor" yazıyorsa "hazırlandı" demek yerine "hazırlanıyor" de.
"""

client = OpenAI(base_url="https://api.groq.com/openai/v1")
conversation = []

class SiparisParam(BaseModel):
    model_config = ConfigDict(extra="forbid")
    siparis_no: str

class KargoParam(BaseModel):
    model_config = ConfigDict(extra="forbid")
    siparis_no: str

class iadeParam(BaseModel):
    model_config = ConfigDict(extra="forbid")
    siparis_no: str
    neden: str


with open("siparis.json", "r", encoding="utf-8") as f:
    icerik = json.loads(f.read())


def logla(arac, args, sonuc):
    kayit = {
        "zaman": datetime.now().isoformat(timespec="seconds"),
        "arac": arac,
        "args": args,
        "sonuc": sonuc,
    }
    with open("arac_log.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(kayit, ensure_ascii=False) + "\n")

def arac_calistir(ad, args):
    fonksiyon = arac_haritasi.get(ad)
    if fonksiyon is None:
        sonuc = {"hata": f"Bilinmeyen araç: {ad}"}
    else:
        try:
            sonuc = fonksiyon(**args)
        except TypeError as e:
            sonuc = {"hata": f"Tip Hatası: {e}"}
        except KeyError as ee:
            sonuc = {"hata": f"Parametre/Anahtar Hatası: {ee}"}
    logla(ad, args, sonuc)
    return sonuc


def siparis_sorgula(siparis_no: str):
    if siparis_no not in icerik["siparisler"]:
        return {"hata": "Sipariş numarası sistemde bulunamadı. Kullanıcıdan kontrol etmesini iste."}

    siparis = icerik["siparisler"][siparis_no]
    sonuc = {
        "durum": siparis["durum"],
        "teslim_tarihi": siparis["teslim_tarihi"],
        "urun": siparis["urun"]
    }

    return sonuc

def kargo_takip(siparis_no: str):
    if siparis_no not in icerik["kargolar"]:
        return {"hata": "Bu siparişe ait kargo kaydı bulunamadı."}

    kargo = icerik["kargolar"][siparis_no]
    sonuc = {
        "kargo_firmasi": kargo["kargo_firmasi"],
        "son_konum": kargo["son_konum"]
    }

    return sonuc

def iade_baslat(siparis_no: str, neden: str):
    if siparis_no not in icerik["siparisler"]:
        return {"Hata":"Sipariş Numarası bulunamadı."}

    siparis_teslim_tarihi = icerik["siparisler"][siparis_no]["teslim_tarihi"]

    if not siparis_teslim_tarihi:
        return {"durum": "Henüz teslim edilmemiş sipariş için iade başlatılamaz."}

    bugun = date.today()
    # String tarihi date nesnesine çeviriyoruz (YYYY-AA-GG formatı varsayıldı)
    teslim_date = date.fromisoformat(siparis_teslim_tarihi)
    gecen_gun = (bugun - teslim_date).days

    if gecen_gun <= 14:
        icerik["siparisler"][siparis_no]["iade_durumu"] = neden
        with open("siparis.json", "w", encoding="utf-8") as f:
            json.dump(icerik, f, ensure_ascii=False, indent=2)

        mesaj = "Siparişin iade bilgisi güncellendi."

        return {"durum": mesaj}
    else:
        hata = "İade talebi alındı ama 14 günü geçtiği için reddedildi."

        return {"durum": hata}

arac_haritasi = {
    "siparis_sorgula": siparis_sorgula,
    "kargo_takip": kargo_takip,
    "iade_baslat": iade_baslat,
}

araclar = [
    {
        "type": "function",
        "name": "siparis_sorgula",
        "description": "Sipariş Durumu, Teslim Tarihi, Ürün bilgilerini al.",
        "parameters": SiparisParam.model_json_schema(),
        "strict": True
    },
    {
        "type": "function",
        "name": "kargo_takip",
        "description": "Kargoyu takip et.",
        "parameters": KargoParam.model_json_schema(),
        "strict": True
    },
    {
        "type": "function",
        "name": "iade_baslat",
        "description": "İade talebi al.",
        "parameters": iadeParam.model_json_schema(),
        "strict": True
    }
]

MAX_TUR = 5

while True:

    komut = input("Komut: ")
    if komut.strip().lower() == "cikis":
        print("Hizmet sonlandırılıyor, iyi günler dileriz...")
        break

    conversation.append({"role": "user", "content": komut})
    arac_adlari = []
    for tur in range(MAX_TUR+1):
        print("Tur:",tur)

        if tur == MAX_TUR:
            print("Araç çağrısı sınırına ulaşıldı, işlem sonlandırıldı.")
            break

        response = client.responses.create(
            model="openai/gpt-oss-20b",
            input=conversation,
            tools=araclar,
            instructions=sys_pro
        )
        msg = ""
        for m in response.output:
            if m.type == "message":
                msg = "message"
                conversation.append({"role":"assistant","content":response.output_text})
                print(response.output_text)
                break

        if msg =="message":
            break

        cagrilan_araclar = [r for r in response.output if r.type == "function_call"]


        if not cagrilan_araclar:
            conversation.append({"role":"assistant", "content":response.output_text})
            print("Model Cevabı:",response.output_text)
            break

        for r in cagrilan_araclar:
            arac_adlari.append(r.name)
            args = json.loads(r.arguments)
            conversation.append({
                "type": "function_call",
                "call_id": r.call_id,
                "name": r.name,
                "arguments": r.arguments,
            })
            sonuc = arac_calistir(r.name, args)
            conversation.append({
                "type": "function_call_output",
                "call_id": r.call_id,
                "output": json.dumps(sonuc, ensure_ascii=False),
            })

        print("Çağrılan Araçlar:", arac_adlari)


"""
Hazırlanmakta olan siparişinin durumunu soran bir mesaj : TR-1001 sipariş numaralı siparişin durumu nedir?
Var olmayan bir sipariş numarasını soran bir mesaj : TR-4099 sipariş numaralı siparişin bilgilerini göster.
"İade etmek istiyorum." (sipariş no ve neden yok)
Eksik bilgileri verdiğin takip mesajı (5 gün önce teslim edilen sipariş için) : TR-1003 sipariş numaralı siparişi iade etmek istiyorum çünkü kötü kokuyor.
"Az önceki siparişin kargo takibi ne durumda?" (sipariş no tekrar edilmeden)
20 gün önce teslim edilen siparişi iade etme talebi
Bugün hava nasıl?
"""

# openai.BadRequestError: Error code: 400 - `input`: `items[0]`: `content`: is required for messages

# openai.BadRequestError: Error code: 400 - Tool choice is required, but model did not call a tool

#openai.BadRequestError: Error code: 400 - invalid JSON body