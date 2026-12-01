import gzip
import json
import os
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta

# Feeds oficiales de Sindicación / Datos Abiertos de PLACSP (contrataciondelsectorpublico.gob.es)
# Cubren Administración General del Estado, CC.AA., Entidades Locales, Agregadas y Contratos Menores
FEEDS = [
    (
        "Estado 643",
        "https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_643/licitacionesPerfilesContratanteCompleto3.atom",
        15,
    ),
    (
        "CCAA y Locales 1044",
        "https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_1044/PlataformasAgregadasComplete.atom",
        15,
    ),
    (
        "Agregadas 644",
        "https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_644/licitacionesAgregadas.atom",
        10,
    ),
    (
        "Contratos Menores 643",
        "https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_643/contratosMenoresPerfilesContratantes.atom",
        15,
    ),
]


def local_name(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def find_text(elem: ET.Element, target: str) -> str:
    for child in elem.iter():
        if local_name(child.tag) == target and child.text and child.text.strip():
            return child.text.strip()
    return ""


def normalize_comunidad(raw_text: str) -> str:
    t = (raw_text or "").lower()
    mapping = [
        ("andaluc", "Andalucía"),
        ("sevilla", "Andalucía"),
        ("málaga", "Andalucía"),
        ("malaga", "Andalucía"),
        ("granada", "Andalucía"),
        ("córdoba", "Andalucía"),
        ("cordoba", "Andalucía"),
        ("cádiz", "Andalucía"),
        ("cadiz", "Andalucía"),
        ("huelva", "Andalucía"),
        ("jaén", "Andalucía"),
        ("jaen", "Andalucía"),
        ("almería", "Andalucía"),
        ("almeria", "Andalucía"),
        ("arag", "Aragón"),
        ("zaragoza", "Aragón"),
        ("huesca", "Aragón"),
        ("teruel", "Aragón"),
        ("asturias", "Asturias"),
        ("oviedo", "Asturias"),
        ("gijón", "Asturias"),
        ("gijon", "Asturias"),
        ("balear", "Illes Balears"),
        ("mallorca", "Illes Balears"),
        ("menorca", "Illes Balears"),
        ("ibiza", "Illes Balears"),
        ("eivissa", "Illes Balears"),
        ("palma", "Illes Balears"),
        ("canarias", "Canarias"),
        ("tenerife", "Canarias"),
        ("gran canaria", "Canarias"),
        ("las palmas", "Canarias"),
        ("cantabria", "Cantabria"),
        ("santander", "Cantabria"),
        ("castilla-la mancha", "Castilla-La Mancha"),
        ("toledo", "Castilla-La Mancha"),
        ("albacete", "Castilla-La Mancha"),
        ("ciudad real", "Castilla-La Mancha"),
        ("cuenca", "Castilla-La Mancha"),
        ("guadalajara", "Castilla-La Mancha"),
        ("castilla y le", "Castilla y León"),
        ("valladolid", "Castilla y León"),
        ("león", "Castilla y León"),
        ("leon", "Castilla y León"),
        ("burgos", "Castilla y León"),
        ("salamanca", "Castilla y León"),
        ("catalu", "Cataluña"),
        ("catalunya", "Cataluña"),
        ("barcelona", "Cataluña"),
        ("girona", "Cataluña"),
        ("lleida", "Cataluña"),
        ("tarragona", "Cataluña"),
        ("valenc", "Comunitat Valenciana"),
        ("valència", "Comunitat Valenciana"),
        ("alicante", "Comunitat Valenciana"),
        ("alacant", "Comunitat Valenciana"),
        ("castell", "Comunitat Valenciana"),
        ("extremadura", "Extremadura"),
        ("badajoz", "Extremadura"),
        ("cáceres", "Extremadura"),
        ("caceres", "Extremadura"),
        ("galicia", "Galicia"),
        ("coruña", "Galicia"),
        ("coruna", "Galicia"),
        ("vigo", "Galicia"),
        ("santiago de compostela", "Galicia"),
        ("ourense", "Galicia"),
        ("lugo", "Galicia"),
        ("madrid", "Comunidad de Madrid"),
        ("murcia", "Región de Murcia"),
        ("navarra", "Navarra"),
        ("pamplona", "Navarra"),
        ("vasco", "País Vasco"),
        ("euskadi", "País Vasco"),
        ("bilbao", "País Vasco"),
        ("donostia", "País Vasco"),
        ("san sebastián", "País Vasco"),
        ("bizkaia", "País Vasco"),
        ("gipuzkoa", "País Vasco"),
        ("álava", "País Vasco"),
        ("alava", "País Vasco"),
        ("rioja", "La Rioja"),
        ("logroño", "La Rioja"),
        ("ceuta", "Ceuta"),
        ("melilla", "Melilla"),
    ]
    for key, val in mapping:
        if key in t:
            return val
    return "Nacional"


def fetch_with_retry(url: str, retries: int = 2) -> bytes:
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "Mozilla/5.0 (compatible; LicitaPro-Harvester/2.1; +https://github.com/k67d2b895f-creator/robot-licitapro)",
                    "Accept": "application/atom+xml, application/xml, text/xml, */*",
                },
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                return resp.read()
        except Exception as err:
            last_err = err
            if attempt < retries:
                time.sleep(0.5 * attempt)
    raise last_err


def parse_feed(xml_bytes: bytes):
    root = ET.fromstring(xml_bytes)
    items = []
    next_url = None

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
        raw_budget = find_text(entry, "TaxExclusiveAmount") or find_text(entry, "TotalAmount") or "0"
        try:
            presupuesto = float(raw_budget.replace(",", "."))
        except ValueError:
            presupuesto = 0.0

        raw_est = find_text(entry, "EstimatedOverallContractAmount") or str(presupuesto)
        try:
            valor_est = float(raw_est.replace(",", "."))
        except ValueError:
            valor_est = presupuesto

        end_date = find_text(entry, "EndDate")[:10]
        if len(end_date) != 10:
            end_date = (datetime.utcnow() + timedelta(days=15)).strftime("%Y-%m-%d")

        loc_raw = f"{find_text(entry, 'CountrySubentity')} {find_text(entry, 'CityName')} {organismo}"
        comunidad = normalize_comunidad(loc_raw)

        type_code = find_text(entry, "TypeCode")
        tipo = "Suministros" if type_code == "1" else "Obras" if type_code == "3" else "Servicios"

        proc_code = find_text(entry, "ProcedureCode")
        proc = (
            "Menor"
            if (proc_code == "6" or (0 < presupuesto < 15000))
            else "Abierto Simplificado"
            if proc_code in ("9", "13")
            else "Abierto"
        )

        status_code = find_text(entry, "ContractFolderStatusCode").upper()
        estado = (
            "Adjudicada"
            if status_code in ("ADJ", "RES")
            else "Evaluación"
            if status_code == "EV"
            else "Publicada / En plazo"
        )

        enlace = "https://contrataciondelestado.es/wps/portal/licitaciones"
        for lnk in entry:
            if local_name(lnk.tag) == "link" and lnk.attrib.get("href"):
                enlace = lnk.attrib["href"].replace(
                    "contrataciondelsectorpublico.gob.es", "contrataciondelestado.es"
                )
                break

        items.append(
            {
                "expediente": exp[:120],
                "titulo": titulo[:500],
                "organismo": organismo[:250],
                "cpv": cpv[:12],
                "presupuesto": presupuesto,
                "valorEstimado": valor_est,
                "fechaLimite": end_date,
                "comunidad": comunidad,
                "tipoContrato": tipo,
                "procedimiento": proc,
                "estadoOficial": estado,
                "enlaceOficial": enlace,
            }
        )

    return items, next_url


def main():
    by_exp = {}
    feed_counts = {}
    started_at = time.monotonic()
    max_runtime_seconds = 300

    for label, start_url, max_pages in FEEDS:
        if time.monotonic() - started_at > max_runtime_seconds:
            print(f"[{label}] Tiempo máximo de ejecución alcanzado; guardando progreso actual.")
            break

        url = start_url
        seen_urls = set()
        count_for_feed = 0

        try:
            for page in range(1, max_pages + 1):
                if time.monotonic() - started_at > max_runtime_seconds:
                    print(f"[{label}] Corte por límite de tiempo en pág {page}.")
                    break
                if not url or url in seen_urls:
                    break
                seen_urls.add(url)
                try:
                    xml_data = fetch_with_retry(url)
                    rows, next_url = parse_feed(xml_data)
                    for r in rows:
                        by_exp[r["expediente"]] = r
                    count_for_feed += len(rows)
                    print(f"[{label}] Pág {page}: +{len(rows)} (acumulado feed: {count_for_feed}, total único: {len(by_exp)})")
                    url = next_url
                except Exception as err:
                    print(f"[{label}] Pág {page} detenida por error: {err}")
                    break
        except Exception as feed_err:
            print(f"[{label}] Error general de feed ignorado para continuar: {feed_err}")

        feed_counts[label] = count_for_feed

    all_items = list(by_exp.values())
    payload = {
        "updated_at": datetime.utcnow().isoformat() + "Z",
        "source": "PLACSP Oficial · contrataciondelsectorpublico.gob.es",
        "stats": {
            "totalItems": len(all_items),
            "feeds": feed_counts,
        },
        "items": all_items,
    }

    with open("licitaciones_espana.json", "w", encoding="utf-8") as f_json:
        json.dump(payload, f_json, ensure_ascii=False)

    with gzip.open("licitaciones_espana.json.gz", "wt", encoding="utf-8") as f_gz:
        json.dump(payload, f_gz, ensure_ascii=False)

    print(f"Catálogo generado: {len(all_items)} expedientes únicos.")


if __name__ == "__main__":
    main()