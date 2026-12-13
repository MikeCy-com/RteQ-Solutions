export const chatGuides:Record<string,{name:string;choices:string[];agent:string;waiting:string;joined:string}>={
 bg:{name:'Български',choices:['Работно време','Адрес','Подновяване на лиценз'],agent:'Разговор със служител',waiting:'Очаквайте отговор от екипа тук.',joined:'Разговаряте с екипа на RTEQ.'},
 de:{name:'Deutsch',choices:['Öffnungszeiten','Adresse','Lizenz verlängern'],agent:'Mit einem Mitarbeiter sprechen',waiting:'Das Team antwortet hier.',joined:'Sie chatten mit dem RTEQ-Team.'},
 es:{name:'Español',choices:['Horario','Dirección','Renovar licencia'],agent:'Hablar con un agente',waiting:'El equipo te responderá aquí.',joined:'Estás hablando con el equipo de RTEQ.'},
 fr:{name:'Français',choices:['Horaires','Adresse','Renouveler une licence'],agent:'Parler à un conseiller',waiting:'Un conseiller vous répondra ici.',joined:'Vous discutez avec l’équipe RTEQ.'},
 it:{name:'Italiano',choices:['Orari','Indirizzo','Rinnovo licenza'],agent:'Parla con un operatore',waiting:'Il team risponderà qui.',joined:'Stai parlando con il team RTEQ.'},
 pl:{name:'Polski',choices:['Godziny otwarcia','Adres','Odnowienie licencji'],agent:'Porozmawiaj z konsultantem',waiting:'Zespół odpowie tutaj.',joined:'Rozmawiasz z zespołem RTEQ.'},
 ro:{name:'Română',choices:['Program de lucru','Adresă','Reînnoire licență'],agent:'Discută cu un operator',waiting:'Echipa va răspunde aici.',joined:'Discuți cu echipa RTEQ.'}
};
export function guideCode(value:unknown){
 return typeof value==='string'&&Object.prototype.hasOwnProperty.call(chatGuides,value)?value:'';
}
