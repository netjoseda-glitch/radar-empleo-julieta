import os
import json
import smtplib
from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import gspread
from google.oauth2.service_account import Credentials
from jobspy import scrape_jobs

# 1. Configuración de búsquedas y filtros
TERMINOS = [
    "admision clinica",
    "atencion al paciente",
    "recepcionista clinica",
    "recepcionista dental",
    "administrativo sanitario",
    "coordinador pacientes"
]

PALABRAS_EXCLUIDAS = [
    "enfermer", "médic", "medic", "odontólog", "odontolog", "higienista",
    "fisioterap", "tcae", "auxiliar de enfermer", "limpieza", "celador",
    "farmacéutic", "farmaceutic", "psicólog", "psicolog", "nutricion",
    "podólog", "podolog", "veterinari", "óptic", "optic", "rayos", "laboratorio"
]

def conectar_sheets():
    creds_json = json.loads(os.environ["GOOGLE_SHEETS_CREDENTIALS"])
    scopes = ["https://www.googleapis.com/auth/spreadsheets"]
    creds = Credentials.from_service_account_info(creds_json, scopes=scopes)
    client = gspread.authorize(creds)
    sheet = client.open_by_key(os.environ["SHEET_ID"]).sheet1
    return sheet

def es_oferta_valida(titulo):
    if not isinstance(titulo, str):
        return False
    titulo_lower = titulo.lower()
    return not any(palabra in titulo_lower for palabra in PALABRAS_EXCLUIDAS)

def buscar_ofertas():
    resultados = []
    for termino in TERMINOS:
        try:
            print(f"Buscando: {termino}...")
            jobs = scrape_jobs(
                site_name=["indeed", "linkedin", "google"],
                search_term=termino,
                google_search_term=f"{termino} Málaga",
                location="Málaga, España",
                results_wanted=15,
                hours_old=72,
                country_indeed="Spain"
            )
            if jobs is not None and not jobs.empty:
                for _, row in jobs.iterrows():
                    titulo = str(row.get("title", "")).strip()
                    enlace = str(row.get("job_url", "")).strip()
                    if enlace and es_oferta_valida(titulo):
                        resultados.append({
                            "fecha": datetime.now().strftime("%d/%m/%Y"),
                            "puesto": titulo,
                            "empresa": str(row.get("company", "No especificada")).strip(),
                            "portal": str(row.get("site", "")).capitalize(),
                            "ubicacion": str(row.get("location", "Málaga")).strip(),
                            "enlace": enlace
                        })
        except Exception as e:
            print(f"Error buscando '{termino}': {e}")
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
    # Leer enlaces ya existentes en la columna F (columna 6)
    enlaces_existentes = set(sheet.col_values(6))

    ofertas_encontradas = buscar_ofertas()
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
        print("Hoy no hay ofertas nuevas.")

if __name__ == "__main__":
    main()
