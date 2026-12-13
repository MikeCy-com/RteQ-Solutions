"""Local topic recognition and multilingual help for common, non-technical questions."""
import re
from assistant_policy import normalized, needs_specialist

TOPICS = (
    ('account',r'password|log[ -]?in|sign[ -]?in|locked out|συνδεση λογαριασμου|κωδικο[υσ]|passwort|contraseña|mot de passe|парол'),
    ('licence',r'licen[cs]|renew|expir|activat|αδει|ανανεω|ληξ|ενεργοποι|lizenz|licenz|licencia|лиценз'),
    ('shipping',r'deliver|tracking|shipment|shipping|parcel|courier|αποστολ|παραδοσ|δεμα|lieferung|envio|livraison|spedizion|достав'),
    ('billing',r'payment|charge|refund|invoice|credit card|πληρωμ|τιμολογ|επιστροφ χρηματ|rechnung|pago|factur|fattur|плащан'),
    ('connection',r'usb|bluetooth|connect|offline|wi-?fi|συνδεσ|verbindung|connexion|conexion|connession|връзк'),
    ('software',r'update|download|install|software|ενημερωσ|εγκαταστ|λογισμικ|mise a jour|aggiorna|actualiza|актуализ'),
    ('sales',r'price|quote|purchase|buy|τιμη|προσφορ|αγορ|preis|precio|prix|prezzo|цена'),
)


def classify(subject, description):
    text=normalized(subject+' '+description)[:5400]
    matches=[name for name,pattern in TOPICS if re.search(r'\b(?:'+pattern+')',text)]
    return {'topic':matches[0] if matches else 'technical' if needs_specialist(text) else 'general',
            'specialist':needs_specialist(text),'also':matches[1:3]}


# Only the fixed guide, verified opening times and official address are used here.
# All other requests in these languages go to staff, without model generation.
GUIDES = {
 'ro': ('program de lucru|orar|cand deschideti','adresa|unde va aflati','licent|reinnoi|prelungire','operator|persoana|agent|consultant',
        'Program de lucru','Adresă','În portal, deschideți lista de dispozitive și selectați asistența pentru dispozitivul dorit. Cererea unei oferte nu prelungește licența.','Solicitarea a fost trimisă echipei RTEQ. Veți primi răspunsul aici.'),
 'pl': ('godziny otwarcia|kiedy otwarte','adres|gdzie jestescie','licencj|odnowi|przedlu','konsultant|czlowiek|pracownik|agent',
        'Godziny otwarcia','Adres','W portalu wybierz urządzenie i otwórz pomoc techniczną. Prośba o wycenę nie przedłuża licencji.','Prośba została przekazana zespołowi RTEQ. Odpowiedź pojawi się tutaj.'),
 'de': ('offnungszeiten|wann.*geoffnet|wann.*offen','adresse|standort|wo seid','lizenz|erneuern','mitarbeiter|mensch|berater',
        'Öffnungszeiten','Adresse','Öffnen Sie im Kundenportal „Tools“ und wählen Sie die gewünschte Verlängerung. Eine Angebotsanfrage verlängert die Lizenz noch nicht.','Ihre Anfrage wurde an das RTEQ-Team weitergeleitet.'),
 'fr': ('horaires|heures d.ouverture','adresse|ou etes','licence|renouvel','conseiller|humain|operateur',
        'Horaires','Adresse','Dans le portail client, ouvrez « Tools » et demandez un devis de renouvellement. La demande ne prolonge pas la licence.','Votre demande a été transmise à l’équipe RTEQ.'),
 'it': ('orari|quando aprite','indirizzo|dove siete','licenza|rinnov','operatore|persona',
        'Orari','Indirizzo','Nel portale clienti, apri “Tools” e richiedi un preventivo di rinnovo. La richiesta non rinnova la licenza.','La richiesta è stata inoltrata al team RTEQ.'),
 'es': ('horario|cuando abren','direccion|donde estan','licencia|renovar','agente|humano|asesor',
        'Horario','Dirección','En el portal del cliente abre «Tools» y solicita un presupuesto de renovación. La solicitud no renueva la licencia.','Tu consulta se ha enviado al equipo de RTEQ.'),
 'bg': ('работно време|кога работите','адрес|къде се намирате','лиценз|поднов','оператор|служител|човек',
        'Работно време','Адрес','В клиентския портал отворете „Tools“ и поискайте оферта за подновяване. Заявката не подновява лиценза автоматично.','Запитването ви е предадено на екипа на RTEQ.'),
}


def is_hours_prompt(question):
    # The Romanian opening-hours button is an exact phrase. Other uses of
    # "program" must still go through specialist routing.
    return normalized(question).strip()=='[ro] program de lucru'


def asks_for_agent(question,language):
    return language in GUIDES and bool(re.search(GUIDES[language][3],normalized(question)))


def guide(question, config):
    text=normalized(question).strip()
    prefix=re.match(r'^\[([a-z]{2})\]\s*',text)
    if not prefix or prefix.group(1) not in GUIDES:
        return None
    language=prefix.group(1)
    words=text[prefix.end():]
    hours,address,licence,human,label,location,renew,transfer=GUIDES[language]
    fallback=(transfer,True,[],[])
    if (needs_specialist(words) and not is_hours_prompt(question)) or re.search(human,words):
        return fallback
    if re.search(hours,words) and config.get('hours'):
        return label+' · '+config['hours'],False,[],[]
    if re.search(address,words) and config.get('location'):
        return location+' · '+config['location'],False,[],[]
    if re.search(licence,words):
        return renew,False,[],[]
    return fallback
