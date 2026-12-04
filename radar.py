import os
import json
import time
import smtplib
from datetime import datetime
from urllib.parse import urlparse
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import gspread
from google.oauth2.service_account import Credentials
from jobspy import scrape_jobs
from duckduckgo_search import DDGS

# 1. Términos para LinkedIn, Indeed, Glassdoor y Google Jobs
TERMINOS = [
    "admision hospital",
    "admision clinica",
    "atencion al paciente",
    "recepcionista clinica",
    "recepcionista dental",
    "administrativo sanitario",
    "secretaria medica",
    "coordinador pacientes"
]

# 2. Rastreo X-Ray dividido en bloques para no saturar el buscador
CONSULTAS_XRAY = [
    # Portales grandes de España
    '(site:infojobs.net OR site:infoempleo.com OR site:jobtoday.com OR site:trabajos.com) ("admisión" OR "atención al paciente" OR "recepcionista clínica" OR "administrativo sanitario") ("Málaga" OR "Torremolinos" OR "Benalmádena")',
    '(site:es.jooble.org OR site:es.talent.com OR site:computrabajo.es OR site:empleate.gob.es OR site:imfe.malaga.eu) ("admisión" OR "atención al paciente" OR "recepcionista clínica" OR "administrativo sanitario") ("Málaga" OR "Torremolinos" OR "Benalmádena")',
    
    # ETTs bloque 1
    '(site:randstad.es OR site:adecco.es OR site:synergie.es OR site:eurofirms.com OR site:manpower.es) ("admisión" OR "paciente" OR "clínica" OR "hospital" OR "sanitario") ("Málaga" OR "Torremolinos" OR "Benalmádena")',
    # ETTs bloque 2
    '(site:nortempo.com OR site:es.gigroup.com OR site:imancorp.es OR site:temporing.es OR site:grupo-crit.com) ("admisión" OR "paciente" OR "clínica" OR "hospital" OR "sanitario") ("Málaga" OR "Torremolinos" OR "Benalmádena")',
    # ETTs bloque 3
    '(site:eulen.com OR site:faster.es OR site:grupoconstant.com OR site:marlex.net OR site:pagepersonnel.es OR site:hays.es) ("admisión" OR "paciente" OR "clínica" OR "hospital" OR "sanitario") ("Málaga" OR "Torremolinos" OR "Benalmádena")',
    
    # Hospitales privados de Málaga
    '(site:quironsalud.es OR site:vithas.es OR site:hmhospitales.com OR site:grupohla.com OR site:hospiten.com) ("admisión" OR "administrativo" OR "recepción" OR "paciente") ("Málaga" OR "Torremolinos" OR "Benalmádena")',
    # Cadenas dentales, oftalmología y estética
    '(site:sanitas.es OR site:adeslasdental.es OR site:vitaldent.com OR site:vivanta.es OR site:clinicabaviera.com OR site:miranza.es OR site:dorsia.es) ("admisión" OR "recepción" OR "recepcionista" OR "paciente" OR "administrativo") ("Málaga" OR "Torremolinos" OR "Benalmádena")',
    # Laboratorios de análisis clínicos
    '(site:synlab.es OR site:laboratorioechevarne.com OR site:megalab.es) ("recepción" OR "administrativo" OR "admisión" OR "paciente") ("Málaga" OR "Torremolinos" OR "Benalmádena")'
]

# 3. Puestos que se descartan siempre si aparecen en el título
PALABRAS_EXCLUIDAS = [
    "dentista", "ortodoncia", "odontólog", "odontolog", "higienista",
    "enfermer", "médic", "medic", "fisioterap", "tcae", "gerocultor",
    "auxiliar de enfermer", "auxiliar dental", "limpieza", "celador",
    "farmacéutic", "farmaceutic", "psicólog", "psicolog", "nutricion",
    "podólog", "podolog", "veterinari", "óptic", "optic", "rayos",
    "marketing", "health & safety", "prevención", "prevencion", "obra",
    "compras", "contable", "comercial", "ventas", "hr ", "rrhh",
    "recursos humanos", "trainee", "becario", "prácticas", "practicas",
    "office manager", "asistente ejecutivo", "executive assistant",
    "conductor", "chofer", "mantenimiento", "cocinero", "camarero",
    "terapeuta", "logopeda", "cirujano", "anestesista", "técnico de", "tecnico de"
]

# 4. El título DEBE contener al menos una de estas raíces administrativas/pacientes
ROLES_PERMITIDOS = [
    "admisi", "recepci", "paciente", "administrativ", "coordinad",
    "secretari", "cita", "autorizaci", "facturaci", "atención al cliente",
    "atencion al cliente", "front desk"
]

# 5. El título, empresa o descripción DEBE pertenecer al sector salud/clínicas
SECTOR_SALUD = [
    "clínic", "clinic", "hospital", "salud", "sanitari", "médic", "medic",
    "dental", "paciente", "quirón", "quiron", "vithas", "hla", "hm ",
    "sanitas", "adeslas", "asisa", "dkv", "vitaldent", "vivanta", "baviera",
    "miranza", "dorsia", "oftalmol", "cardiol", "hemodinam", "radiolog",
    "diagnóstic", "diagnostic", "policlínic", "policlinic", "centro médico",
    "centro medico", "estética", "estetica", "fisioterap", "podolog", "mutua",
    "aseguradora", "hospiten", "synlab", "echevarne", "megalab", "residencia",
    "sociosanitari"
]

# 6. Filtro geográfico estricto: Málaga capital, Torremolinos y Benalmádena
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
    texto_completo = f"{titulo} {empresa} {descripcion}".lower()

    if not ubicacion_valida(ubicacion, titulo):
        return False

    if any(p in titulo_l for p in PALABRAS_EXCLUIDAS):
        return False

    if not any(r in titulo_l for r in ROLES_PERMITIDOS):
        return False

    if not any(s in texto_completo for s in SECTOR_SALUD):
        return False

    return True

def buscar_con_jobspy():
    resultados = []
    for termino in TERMINOS:
        try:
            print(f"[JobSpy] Buscando: {termino}...")
            jobs = scrape_jobs(
                site_name=["indeed", "linkedin", "glassdoor", "google"],
                search_term=termino,
                google_search_term=f"{termino} Malaga",
                location="Málaga, España",
                results_wanted=20,
                hours_old=72,
                country_indeed="Spain"
            )
            if jobs is not None and not jobs.empty:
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
                            "portal": str(row.get("site", "")).capitalize(),
                            "ubicacion": ubicacion,
                            "enlace": enlace
                        })
        except Exception as e:
            print(f"[JobSpy] Error buscando '{termino}': {e}")
    return resultados

def buscar_en_portales_y_etts():
    resultados = []
    with DDGS() as ddgs:
        for i, consulta in enumerate(CONSULTAS_XRAY, 1):
            try:
                print(f"[X-Ray {i}/{len(CONSULTAS_XRAY)}] Rastreo en portales/ETTs/hospitales...")
                hits = ddgs.text(consulta, region="es-es", timelimit="w", max_results=15)
                if hits:
                    for h in hits:
                        titulo = str(h.get("title", "")).strip()
                        enlace = str(h.get("href", "")).strip()
                        cuerpo = str(h.get("body", "")).strip()

                        if not enlace:
                            continue

                        dominio = urlparse(enlace).netloc.replace("www.", "")
                        if es_oferta_valida(titulo, dominio, cuerpo, cuerpo):
                            resultados.append({
                                "fecha": datetime.now().strftime("%d/%m/%Y"),
                                "puesto": titulo,
                                "empresa": dominio,
                                "portal": dominio,
                                "ubicacion": "Málaga / Costa",
                                "enlace": enlace
                            })
                time.sleep(2.5)
            except Exception as e:
                print(f"[X-Ray {i}] Error en consulta: {e}")
    return resultados

def enviar_email(nuevas_ofertas):
    remitente = os.environ["GMAIL_USER"]
    password = os.environ["GMAIL_APP_PASSWORD"]
    destinatario = os.environ["DESTINATARIO_EMAIL"]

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
        <p style="font-size:12px; color:#777; margin-top:20px;">
            Todas estas ofertas ya se han guardado automáticamente en tu hoja de Google Sheets.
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
    enlaces_existentes = set(sheet.col_values(6))

    ofertas_encontradas = buscar_con_jobspy() + buscar_en_portales_y_etts()
    nuevas = []
    vistos_hoy = set()

    for o in ofertas_encontradas:
        url = o["enlace"]
        if url not in enlaces_existentes and url not in vistos_hoy:
            vistos_hoy.add(url)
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
