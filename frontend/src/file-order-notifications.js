const statusNames={
 draft:['Draft','Πρόχειρο'],submitted:['Submitted','Υποβλήθηκε'],working:['In progress','Σε εξέλιξη'],
 quality_review:['Quality review','Έλεγχος ποιότητας'],revision_requested:['Revision requested','Ζητήθηκε διόρθωση'],
 partially_fulfilled:['Partially delivered','Μερική παράδοση'],fulfilled:['Completed','Ολοκληρώθηκε'],cancelled:['Cancelled','Ακυρώθηκε'],
};

export function fileOrderStatusLabel(status,language='en'){
 return statusNames[status]?.[language==='el'?1:0]||status;
}
