import os
import re
import json
import time
import smtplib
import requests
from datetime import datetime, timedelta
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import gspread
from google.oauth2.service_account import Credentials
from jobspy import scrape_jobs

# ==============================================================================
# CONTROL DE TIEMPO (SOLO TIENES QUE CAMBIAR ESTE NÚMERO)
# 30 = Último mes (para la primera barrida)
# 3  = Últimas 72 horas (para dejarlo definitivo cada día)
# ==============================================================================
DIAS_ATRAS = 30

# 1. Términos de búsqueda
TERMINOS = [
    "admision",
    "recepcionista",
    "clinica",
    "hospital",
    "dental",
    "secretaria medica",
    "admision clinica",
    "admision hospital",
    "atencion al paciente",
    "recepcionista clinica",
    "recepcionista dental",
    "administrativo sanitario",
    "administrativo clinica",
    "secretaria medica",
    "coordinador pacientes"
]

# 2. Puestos o sectores descartados siempre
PALABRAS_EXCLUIDAS = [
    "dentista", "ortodoncia", "odontólog", "odontolog", "higienista",
    "enfermer", "médic", "medic", "fisioterap", "tcae", "gerocultor",
    "auxiliar de enfermer", "auxiliar dental", "limpieza", "celador",
    "farmacéutic", "farmaceutic", "psicólog", "psicolog", "nutricion",
    "podólog", "podolog", "veterinari", "óptic", "optic", "rayos",
    "marketing", "health & safety", "prevención", "prevencion", "obra",
    "compras", "contable", "comercial", "ventas", "rrhh", "recursos humanos",
    "trainee", "becario", "prácticas", "practicas", "office manager",
    "asistente ejecutivo", "executive assistant", "conductor", "chofer",
    "mantenimiento", "cocinero", "camarero", "terapeuta", "logopeda",
    "cirujano", "anestesista", "hotel", "resort", "hostel", "turismo",
    "barcelo", "barceló", "meliá", "melia", "nh hoteles", "occidental", "hospitality"
]

# 3. Roles administrativos / admisión permitidos en el título
ROLES_PERMITIDOS = [
    "admisi", "recepci", "paciente", "administrativ", "coordinad",
    "secretari", "cita", "autorizaci", "facturaci", "atención al cliente",
    "atencion al cliente", "front desk"
]

# 4. Sector salud obligatorio (palabra completa para evitar falsos positivos)
PATRON_SALUD = re.compile(
    r"\b(clínic\w*|clinic\w*|hospital(?:es|ari\w*)?|salud|sanitari\w*|médic\w*|medic\w*|"
    r"dental\w*|paciente\w*|quirón\w*|quiron\w*|vithas|hla|hm|sanitas|adeslas|"
    r"asisa|dkv|vitaldent|vivanta|baviera|miranza|dorsia|oftalmol\w*|cardiol\w*|"
    r"hemodinam\w*|radiolog\w*|policlínic\w*|policlinic\w*|fisioterap\w*|"
    r"podolog\w*|mutua\w*|aseguradora\w*|hospiten|synlab|echevarne|megalab|"
    r"sociosanitari\w*)\b",
    re.IGNORECASE
)

# 5. Filtro geográfico estricto: Málaga capital, Torremolinos y Benalmádena
ZONAS_PERMITIDAS = [
    "málaga", "malaga", "torremolinos", "benalmádena", "benalmadena",
    "arroyo de la miel", "teatinos", "churriana"
]

ZONAS_EXCLUIDAS = [
    "marbella", "torre del mar", "vélez", "velez", "fuengirola", "mijas",
    "estepona", "antequera", "ronda", "nerja", "rincón de la victoria",
    "rincon de la victoria", "alhaurín", "alhaurin", "coín", "coin",
    "cártama", "cartama", "san pedro", "puerto banús", "manilva",
    "torrox", "frigiliana", "casares", "campanillas", "archidona", "álora", "alora",
    "madrid", "barcelona", "sevilla", "valencia", "granada", "córdoba", "cordoba", "cádiz", "cadiz"
]

def conectar_sheets():
    creds_json = json.loads(os.environ["GOOGLE_SHEETS_CREDENTIALS"])
    scopes = ["https://www.googleapis.com/auth/spreadsheets"]
    creds = Credentials.from_service_account_info(creds_json, scopes=scopes)
    client = gspread.authorize(creds)
    sheet = client.open_by_key(os.environ["SHEET_ID"]).sheet1
    return sheet

def ubicacion_valida(ubicacion, titulo):
    texto_geo = f"{ubicacion} {titulo}".lower()
    if any(z in texto_geo for z in ZONAS_EXCLUIDAS):
        return False
    return any(z in texto_geo for z in ZONAS_PERMITIDAS)

def es_oferta_valida(titulo, empresa, ubicacion, descripcion):
    if not isinstance(titulo, str) or not titulo.strip():
        return False

    titulo_l = titulo.lower()
    empresa_l = str(empresa).lower()
    texto_completo = f"{titulo} {empresa} {descripcion}"

    if not ubicacion_valida(ubicacion, titulo):
        return False

    if any(p in titulo_l or p in empresa_l for p in PALABRAS_EXCLUIDAS):
        return False

    if not any(r in titulo_l for r in ROLES_PERMITIDOS):
        return False

    if not PATRON_SALUD.search(texto_completo):
        return False

    return True

def buscar_en_jooble():
    api_key = os.environ.get("JOOBLE_API_KEY", "").strip()
    if not api_key:
        print("[Jooble] Falta JOOBLE_API_KEY.")
        return []

    resultados = []
    total_brutos = 0
    fecha_limite = datetime.now() - timedelta(days=DIAS_ATRAS)
    url = f"https://es.jooble.org/api/{api_key}"

    for termino in TERMINOS:
        try:
            payload = {
                "keywords": termino,
                "location": "Málaga",
                "radius": "25",
                "page": "1"
            }
            resp = requests.post(url, json=payload, timeout=15)
            if resp.status_code == 200:
                jobs = resp.json().get("jobs", [])
                total_brutos += len(jobs)
                for j in jobs:
                    # Filtrar por fecha si viene informada
                    updated = str(j.get("updated", ""))[:10]
                    if updated:
                        try:
                            fecha_oferta = datetime.strptime(updated, "%Y-%m-%d")
                            if fecha_oferta < fecha_limite:
                                continue
                        except ValueError:
                            pass

                    titulo = str(j.get("title", "")).strip()
                    empresa = str(j.get("company", "No especificada")).strip() or "No especificada"
                    ubicacion = str(j.get("location", "Málaga")).strip()
                    descripcion = str(j.get("snippet", "")).strip()
                    enlace = str(j.get("link", "")).strip()
                    fuente = str(j.get("source", "Jooble")).strip()

                    if enlace and es_oferta_valida(titulo, empresa, ubicacion, descripcion):
                        resultados.append({
                            "fecha": datetime.now().strftime("%d/%m/%Y"),
                            "puesto": titulo,
                            "empresa": empresa,
                            "portal": f"Jooble ({fuente})",
                            "ubicacion": ubicacion,
                            "enlace": enlace
                        })
            else:
                print(f"[Jooble] Error HTTP {resp.status_code} para '{termino}'")
            time.sleep(0.5)
        except Exception as e:
            print(f"[Jooble] Error buscando '{termino}': {e}")

    print(f"[Jooble] Analizadas {total_brutos} ofertas brutas -> {len(resultados)} válidas.")
    return resultados

def buscar_en_indeed():
    resultados = []
    total_brutos = 0
    horas = DIAS_ATRAS * 24

    for termino in TERMINOS:
        try:
            jobs = scrape_jobs(
                site_name=["indeed"],
                search_term=termino,
                location="Málaga, España",
                results_wanted=25,
                hours_old=horas,
                country_indeed="Spain"
            )
            if jobs is not None and not jobs.empty:
                total_brutos += len(jobs)
                for _, row in jobs.iterrows():
                    titulo = str(row.get("title", "")).strip()
                    empresa = str(row.get("company", "No especificada")).strip()
                    ubicacion = str(row.get("location", "Málaga")).strip()
                    descripcion = str(row.get("description", "")).strip()
                    enlace = str(row.get("job_url", "")).strip()

                    if enlace and es_oferta_valida(titulo, empresa, ubicacion, descripcion):
                        resultados.append({
                            "fecha": datetime.now().strftime("%d/%m/%Y"),
                            "puesto": titulo,
                            "empresa": empresa,
                            "portal": "Indeed",
                            "ubicacion": ubicacion,
                            "enlace": enlace
                        })
        except Exception as e:
            print(f"[Indeed] Error buscando '{termino}': {e}")

    print(f"[Indeed] Analizadas {total_brutos} ofertas brutas -> {len(resultados)} válidas.")
    return resultados

def enviar_email(nuevas_ofertas):
    remitente = os.environ["GMAIL_USER"]
    password = os.environ["GMAIL_APP_PASSWORD"]
    destinatario = os.environ["DESTINATARIO_EMAIL"]
    sheet_url = f"https://docs.google.com/spreadsheets/d/{os.environ['SHEET_ID']}/edit"

    asunto = f"🩺 {len(nuevas_ofertas)} nuevas ofertas sanitarias en Málaga ({datetime.now().strftime('%d/%m')})"

    filas_html = ""
    for o in nuevas_ofertas:
        filas_html += f"""
        <div style="border:1px solid #e0e0e0; border-radius:8px; padding:12px; margin-bottom:12px; font-family:Arial, sans-serif;">
            <h3 style="margin:0 0 6px 0; color:#1a73e8;">{o['puesto']}</h3>
            <p style="margin:0 0 8px 0; color:#444; font-size:14px;">
                <strong>Clínica/Empresa:</strong> {o['empresa']}<br>
                <strong>Portal:</strong> {o['portal']} | <strong>Zona:</strong> {o['ubicacion']}
            </p>
            <a href="{o['enlace']}" style="display:inline-block; background:#1a73e8; color:#fff; padding:8px 14px; text-decoration:none; border-radius:5px; font-size:14px;">
                Ver oferta e inscribirse
            </a>
        </div>
        """

    cuerpo_html = f"""
    <html>
    <body style="font-family:Arial, sans-serif; color:#222;">
        <h2>Buenos días Julieta, aquí tienes las ofertas nuevas de hoy:</h2>
        {filas_html}
        <p style="margin-top:20px;">
            <a href="{sheet_url}" style="display:inline-block; background:#0f9d58; color:#fff; padding:10px 16px; text-decoration:none; border-radius:5px; font-size:14px;">
                Abrir hoja de seguimiento (Google Sheets)
            </a>
        </p>
    </body>
    </html>
    """

    msg = MIMEMultipart("alternative")
    msg["Subject"] = asunto
    msg["From"] = remitente
    msg["To"] = destinatario
    msg.attach(MIMEText(cuerpo_html, "html"))

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
        server.login(remitente, password)
        server.sendmail(remitente, destinatario, msg.as_string())
    print("Email enviado correctamente.")

def main():
    sheet = conectar_sheets()
    filas_existentes = sheet.get_all_values()

    enlaces_existentes = set()
    puestos_existentes = set()
    for fila in filas_existentes[1:]:
        if len(fila) >= 6:
            enlaces_existentes.add(fila[5].strip())
            puestos_existentes.add((fila[1].strip().lower(), fila[2].strip().lower()))

    ofertas_encontradas = buscar_en_jooble() + buscar_en_indeed()
    nuevas = []
    vistos_enlaces = set()
    vistos_puestos = set()

    for o in ofertas_encontradas:
        url = o["enlace"]
        clave_puesto = (o["puesto"].lower(), o["empresa"].lower())

        if (
            url not in enlaces_existentes
            and url not in vistos_enlaces
            and clave_puesto not in puestos_existentes
            and clave_puesto not in vistos_puestos
        ):
            vistos_enlaces.add(url)
            vistos_puestos.add(clave_puesto)
            nuevas.append(o)

    if nuevas:
        filas_para_sheets = [
            [o["fecha"], o["puesto"], o["empresa"], o["portal"], o["ubicacion"], o["enlace"], "Pendiente"]
            for o in nuevas
        ]
        sheet.append_rows(filas_para_sheets)
        print(f"Añadidas {len(nuevas)} ofertas nuevas a Google Sheets.")
        enviar_email(nuevas)
    else:
        print("Hoy no hay ofertas nuevas que pasen el filtro.")

if __name__ == "__main__":
    main()
