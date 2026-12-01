import json
import gzip
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta

FEEDS = [
    ("Estado 643", "https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_643/licitacionesPerfilesContratanteCompleto3.atom", 400),
    ("CCAA y Locales 1044", "https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_1044/PlataformasAgregadasComplete.atom", 400),
    ("Agregadas 644", "https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_644/licitacionesAgregadas.atom", 250),
    ("Contratos Menores 643", "https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_643/contratosMenoresPerfilesContratantes.atom", 400),
]

def local_name(tag):
    return tag.split("}", 1)[-1] if "}" in tag else tag

def find_text(elem, target):
    for child in elem.iter():
        if local_name(child.tag) == target and child.text:
            return child.text.strip()
    return ""

def normalize_comunidad(raw_text):
    t = raw_text.lower()
    mapping = [
        ("andaluc", "Andalucía"), ("sevilla", "Andalucía"), ("málaga", "Andalucía"),
        ("arag", "Aragón"), ("zaragoza", "Aragón"),
        ("asturias", "Asturias"), ("oviedo", "Asturias"),
        ("balear", "Illes Balears"), ("palma", "Illes Balears"),
        ("canarias", "Canarias"), ("tenerife", "Canarias"), ("palmas", "Canarias"),
        ("cantabria", "Cantabria"), ("santander", "Cantabria"),
        ("castilla-la mancha", "Castilla-La Mancha"), ("toledo", "Castilla-La Mancha"),
        ("castilla y le", "Castilla y León"), ("valladolid", "Castilla y León"),
        ("catalu", "Cataluña"), ("barcelona", "Cataluña"),
        ("valenc", "Comunitat Valenciana"), ("alicante", "Comunitat Valenciana"), ("castell", "Comunitat Valenciana"),
        ("extremadura", "Extremadura"), ("badajoz", "Extremadura"),
        ("galicia", "Galicia"), ("coruña", "Galicia"), ("vigo", "Galicia"),
        ("madrid", "Comunidad de Madrid"),
        ("murcia", "Región de Murcia"),
        ("navarra", "Navarra"), ("pamplona", "Navarra"),
        ("vasco", "País Vasco"), ("euskadi", "País Vasco"), ("bizkaia", "País Vasco"), ("gipuzkoa", "País Vasco"),
        ("rioja", "La Rioja"),
        ("ceuta", "Ceuta y Melilla"), ("melilla", "Ceuta y Melilla"),
    ]
    for key, val in mapping:
        if key in t:
            return val
    return "Nacional"

def parse_feed(xml_bytes, catalog):
    root = ET.fromstring(xml_bytes)
    next_url = None
    count = 0

    for link in root:
        if local_name(link.tag) == "link" and link.attrib.get("rel") == "next":
            next_url = link.attrib.get("href")

    for entry in root:
        if local_name(entry.tag) != "entry":
            continue
        exp = find_text(entry, "ContractFolderID") or find_text(entry, "id").split("/")[-1]
        titulo = find_text(entry, "Name") or find_text(entry, "title")
        if not exp or not titulo:
            continue

        organismo = "Órgano de Contratación Público"
        for cp in entry.iter():
            if local_name(cp.tag) == "LocatedContractingParty":
                org_candidate = find_text(cp, "Name")
                if org_candidate:
                    organismo = org_candidate
                break

        cpv = find_text(entry, "ItemClassificationCode") or "72000000"
        presupuesto = float(find_text(entry, "TaxExclusiveAmount") or find_text(entry, "TotalAmount") or 0)
        valor_est = float(find_text(entry, "EstimatedOverallContractAmount") or presupuesto)
        end_date = find_text(entry, "EndDate")[:10]
        if len(end_date) != 10:
            end_date = (datetime.utcnow() + timedelta(days=15)).strftime("%Y-%m-%d")

        loc_raw = f"{find_text(entry, 'CountrySubentity')} {find_text(entry, 'CityName')} {organismo}"
        comunidad = normalize_comunidad(loc_raw)

        type_code = find_text(entry, "TypeCode")
        tipo = "Suministros" if type_code == "1" else "Obras" if type_code == "3" else "Servicios"

        proc_code = find_text(entry, "ProcedureCode")
        proc = "Menor" if (proc_code == "6" or (0 < presupuesto < 15000)) else "Abierto Simplificado" if proc_code in ("9", "13") else "Abierto"

        status_code = find_text(entry, "ContractFolderStatusCode").upper()
        estado = "Adjudicada" if status_code in ("ADJ", "RES") else "Evaluación" if status_code == "EV" else "Publicada / En plazo"

        enlace = "https://contrataciondelestado.es/wps/portal/licitaciones"
        for lnk in entry:
            if local_name(lnk.tag) == "link" and lnk.attrib.get("href"):
                enlace = lnk.attrib["href"].replace("contrataciondelsectorpublico.gob.es", "contrataciondelestado.es")
                break

        catalog[exp[:120]] = {
            "expediente": exp[:120],
            "titulo": titulo[:400],
            "organismo": organismo[:220],
            "cpv": cpv[:12],
            "presupuesto": presupuesto,
            "valorEstimado": valor_est,
            "fechaLimite": end_date,
            "comunidad": comunidad,
            "tipoContrato": tipo,
            "procedimiento": proc,
            "estadoOficial": estado,
            "enlaceOficial": enlace
        }
        count += 1

    return count, next_url

if __name__ == "__main__":
    catalog = {}
    for label, start_url, max_pages in FEEDS:
        url = start_url
        for page in range(1, max_pages + 1):
            if not url:
                break
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "LicitaPro-GitHubBot/1.0"})
                with urllib.request.urlopen(req, timeout=30) as resp:
                    xml_data = resp.read()
                added, next_url = parse_feed(xml_data, catalog)
                print(f"[{label}] Pág {page}: {added} leídas (Total único: {len(catalog)})")
                url = next_url
            except Exception as err:
                print(f"[{label}] Pág {page} fin/aviso: {err}")
                break

    payload = {
        "updated_at": datetime.utcnow().isoformat() + "Z",
        "total": len(catalog),
        "items": list(catalog.values())
    }
    with gzip.open("licitaciones_espana.json.gz", "wt", encoding="utf-8") as gz_file:
        json.dump(payload, gz_file, ensure_ascii=False)
    print(f"Guardado licitaciones_espana.json.gz con {len(catalog)} expedientes únicos.")
