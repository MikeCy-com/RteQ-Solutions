"""RTEQ starter search labels. No years, engine specifications or compatibility claims."""
import re
import unicodedata

DIRECTORY = (
    ("audi", "Audi", {
        "car": ["A1", "A3", "A4", "A5", "A6", "A7", "A8", "Q2", "Q3", "Q5", "Q7", "Q8", "TT", "e-tron"],
    }),
    ("bmw", "BMW", {
        "car": ["1 Series", "2 Series", "3 Series", "4 Series", "5 Series", "6 Series", "7 Series", "8 Series", "X1", "X2", "X3", "X4", "X5", "X6", "X7", "i3", "i4", "iX"],
        "motorcycle": ["R 1250 GS", "R 1300 GS", "S 1000 RR"],
    }),
    ("mercedes-benz", "Mercedes-Benz", {
        "car": ["A-Class", "B-Class", "C-Class", "E-Class", "S-Class", "CLA", "CLS", "GLA", "GLB", "GLC", "GLE", "GLS", "G-Class", "EQA", "EQE", "EQS"],
        "van": ["Citan", "Vito", "Sprinter", "V-Class"],
        "truck": ["Actros", "Arocs", "Atego", "Econic", "Axor", "Unimog", "eActros"],
        "bus": ["Citaro", "Tourismo", "Intouro", "Conecto"],
    }),
    ("volkswagen", "Volkswagen", {
        "car": ["Golf", "Polo", "Passat", "Tiguan", "Touareg", "T-Roc", "T-Cross", "Arteon", "ID.3", "ID.4", "ID.5"],
        "van": ["Transporter", "Caddy", "Crafter", "Multivan", "ID. Buzz"],
        "truck": ["Amarok"],
    }),
    ("skoda", "Škoda", {
        "car": ["Fabia", "Octavia", "Superb", "Kodiaq", "Karoq", "Scala", "Enyaq"],
    }),
    ("seat", "SEAT", {
        "car": ["Ibiza", "Leon", "Ateca", "Arona"],
    }),
    ("cupra", "CUPRA", {
        "car": ["Formentor", "Leon", "Born", "Ateca"],
    }),
    ("opel", "Opel", {
        "car": ["Corsa", "Astra", "Insignia", "Mokka", "Grandland"],
        "van": ["Combo", "Vivaro", "Movano"],
    }),
    ("ford", "Ford", {
        "car": ["Fiesta", "Focus", "Mondeo", "Kuga", "Puma", "Mustang"],
        "van": ["Transit", "Transit Custom", "Transit Connect", "Transit Courier"],
        "truck": ["Ranger", "F-150"],
    }),
    ("renault", "Renault", {
        "car": ["Clio", "Megane", "Captur", "Scenic", "Kadjar", "Zoe"],
        "van": ["Kangoo", "Trafic", "Master"],
    }),
    ("peugeot", "Peugeot", {
        "car": ["208", "308", "508", "2008", "3008", "5008"],
        "van": ["Partner", "Expert", "Boxer"],
    }),
    ("citroen", "Citroën", {
        "car": ["C1", "C3", "C4", "C5 Aircross"],
        "van": ["Berlingo", "Jumpy", "Jumper"],
    }),
    ("fiat", "Fiat", {
        "car": ["500", "Panda", "Tipo", "Punto"],
        "van": ["Doblo", "Ducato", "Scudo", "Fiorino"],
    }),
    ("alfa-romeo", "Alfa Romeo", {
        "car": ["Giulia", "Stelvio", "Giulietta", "Tonale"],
    }),
    ("volvo", "Volvo", {
        "car": ["S60", "S90", "V40", "V60", "V90", "XC40", "XC60", "XC90", "EX30"],
        "truck": ["FH", "FH16", "FM", "FMX", "FE", "FL", "FH Aero"],
        "bus": ["7900", "8900", "9700", "9900"],
    }),
    ("porsche", "Porsche", {
        "car": ["911", "Cayenne", "Macan", "Panamera", "Taycan"],
    }),
    ("toyota", "Toyota", {
        "car": ["Yaris", "Corolla", "Auris", "Prius", "RAV4", "C-HR", "Land Cruiser", "Camry"],
        "van": ["Proace", "Hiace"],
        "truck": ["Hilux", "Tundra"],
    }),
    ("lexus", "Lexus", {
        "car": ["IS", "RX", "NX", "UX", "ES"],
    }),
    ("honda", "Honda", {
        "car": ["Civic", "Accord", "Jazz", "CR-V", "HR-V"],
        "motorcycle": ["Africa Twin", "CB500X", "CBR1000RR"],
        "atv": ["FourTrax"],
    }),
    ("nissan", "Nissan", {
        "car": ["Micra", "Qashqai", "Juke", "X-Trail", "Leaf"],
        "truck": ["Navara", "Cabstar"],
        "van": ["NV200", "Primastar", "Interstar"],
    }),
    ("mazda", "Mazda", {
        "car": ["Mazda2", "Mazda3", "Mazda6", "CX-3", "CX-5", "MX-5"],
    }),
    ("subaru", "Subaru", {
        "car": ["Impreza", "Forester", "Outback", "WRX"],
    }),
    ("mitsubishi", "Mitsubishi", {
        "car": ["Outlander", "ASX", "Pajero"],
        "truck": ["L200"],
    }),
    ("suzuki", "Suzuki", {
        "car": ["Swift", "Vitara", "Jimny", "S-Cross"],
        "motorcycle": ["V-Strom", "Hayabusa"],
    }),
    ("hyundai", "Hyundai", {
        "car": ["i10", "i20", "i30", "Tucson", "Santa Fe", "Kona", "IONIQ 5"],
        "van": ["H-1", "Staria"],
        "truck": ["Mighty", "Xcient"],
    }),
    ("kia", "Kia", {
        "car": ["Picanto", "Ceed", "Sportage", "Sorento", "Niro", "EV6"],
        "van": ["Pregio"],
    }),
    ("genesis", "Genesis", {
        "car": ["G70", "G80", "GV70", "GV80"],
    }),
    ("chevrolet", "Chevrolet", {
        "car": ["Cruze", "Camaro", "Corvette"],
        "truck": ["Silverado", "Colorado"],
    }),
    ("cadillac", "Cadillac", {
        "car": ["Escalade", "CT5"],
    }),
    ("gmc", "GMC", {
        "truck": ["Sierra", "Canyon"],
    }),
    ("tesla", "Tesla", {
        "car": ["Model S", "Model X", "Model 3", "Model Y"],
    }),
    ("byd", "BYD", {
        "car": ["Atto 3", "Dolphin", "Seal"],
        "bus": ["K9"],
        "truck": ["T8"],
    }),
    ("mg", "MG", {
        "car": ["MG4", "ZS", "HS"],
    }),
    ("geely", "Geely", {
        "car": ["Coolray", "Atlas"],
    }),
    ("isuzu", "Isuzu", {
        "truck": ["N-Series", "F-Series", "D-Max", "Giga"],
    }),
    ("iveco", "Iveco", {
        "truck": ["Stralis", "S-Way", "X-Way", "T-Way", "Eurocargo", "Trakker", "EuroStar"],
        "van": ["Daily"],
        "bus": ["Crossway", "Urbanway", "Evadys"],
    }),
    ("man", "MAN", {
        "truck": ["TGX", "TGS", "TGM", "TGL", "TGA"],
        "van": ["TGE"],
        "bus": ["Lion's City", "Lion's Coach", "Lion's Intercity"],
    }),
    ("scania", "Scania", {
        "truck": ["R Series", "S Series", "G Series", "P Series", "L Series", "XT", "4 Series"],
        "bus": ["Citywide", "Interlink", "Touring"],
    }),
    ("jaguar", "Jaguar", {
        "car": ["XE", "XF", "F-Pace", "I-Pace"],
    }),
    ("land-rover", "Land Rover", {
        "car": ["Defender", "Discovery", "Discovery Sport", "Range Rover", "Range Rover Sport", "Range Rover Evoque"],
    }),
    ("maserati", "Maserati", {
        "car": ["Ghibli", "Levante", "Quattroporte"],
    }),
    ("ferrari", "Ferrari", {
        "car": ["458", "488", "F8", "Portofino"],
    }),
    ("lamborghini", "Lamborghini", {
        "car": ["Huracan", "Aventador", "Urus"],
    }),
    ("ford-trucks", "Ford Trucks", {
        "truck": ["F-MAX", "Cargo", "F-LINE"],
    }),
    ("renault-trucks", "Renault Trucks", {
        "truck": ["T", "T High", "C", "K", "D", "D Wide", "Magnum", "Premium", "Midlum", "Kerax"],
    }),
    ("daf", "DAF", {
        "truck": ["XF", "XG", "XG+", "CF", "LF", "XB", "XD", "XF105", "XF95"],
    }),
    ("fuso", "FUSO", {
        "truck": ["Canter", "eCanter", "Fighter", "Super Great"],
    }),
    ("hino", "Hino", {
        "truck": ["300 Series", "500 Series", "700 Series"],
    }),
    ("tatra", "Tatra", {
        "truck": ["Phoenix", "Force"],
    }),
    ("bmc", "BMC", {
        "truck": ["Tugra"],
    }),
    ("freightliner", "Freightliner", {
        "truck": ["Cascadia", "M2"],
    }),
    ("kenworth", "Kenworth", {
        "truck": ["T680", "T880", "W900"],
    }),
    ("peterbilt", "Peterbilt", {
        "truck": ["579", "389"],
    }),
    ("international", "International", {
        "truck": ["LT Series", "RH Series"],
    }),
    ("mack", "Mack", {
        "truck": ["Anthem", "Granite"],
    }),
    ("setra", "Setra", {
        "bus": ["ComfortClass", "TopClass", "MultiClass"],
    }),
    ("neoplan", "Neoplan", {
        "bus": ["Cityliner", "Skyliner", "Tourliner"],
    }),
    ("solaris", "Solaris", {
        "bus": ["Urbino", "Trollino"],
    }),
    ("van-hool", "Van Hool", {
        "bus": ["TX", "EX"],
    }),
    ("dacia", "Dacia", {
        "car": ["Duster", "Logan", "Sandero", "Jogger"],
    }),
    ("mini", "MINI", {
        "car": ["Cooper", "Countryman", "Clubman"],
    }),
    ("jeep", "Jeep", {
        "car": ["Wrangler", "Renegade", "Compass", "Grand Cherokee"],
    }),
    ("smart", "Smart", {
        "car": ["Fortwo", "Forfour"],
    }),
    ("saab", "Saab", {
        "car": ["9-3", "9-5"],
    }),
    ("john-deere", "John Deere", {
        "agricultural": ["5M", "6M", "6R", "7R", "8R", "9R"],
    }),
    ("new-holland", "New Holland", {
        "agricultural": ["T5", "T6", "T7", "T8", "T9"],
    }),
    ("case-ih", "Case IH", {
        "agricultural": ["Puma", "Maxxum", "Magnum", "Steiger"],
    }),
    ("fendt", "Fendt", {
        "agricultural": ["500 Vario", "700 Vario", "900 Vario"],
    }),
    ("massey-ferguson", "Massey Ferguson", {
        "agricultural": ["5S", "6S", "7S", "8S"],
    }),
    ("claas", "CLAAS", {
        "agricultural": ["Arion", "Axion", "Lexion"],
    }),
    ("jcb", "JCB", {
        "construction": ["3CX", "4CX", "Loadall", "JS220"],
        "agricultural": ["Fastrac"],
    }),
    ("caterpillar", "Caterpillar", {
        "construction": ["320", "330", "950", "D6"],
        "industrial": ["C7.1", "C9.3", "C13", "C15"],
    }),
    ("komatsu", "Komatsu", {
        "construction": ["PC210", "PC290", "WA470"],
    }),
    ("volvo-ce", "Volvo CE", {
        "construction": ["EC220", "L120", "A40"],
    }),
    ("liebherr", "Liebherr", {
        "construction": ["R 920", "L 566"],
    }),
    ("bobcat", "Bobcat", {
        "construction": ["S650", "T770", "E50"],
    }),
    ("kubota", "Kubota", {
        "construction": ["KX080", "U50"],
        "agricultural": ["M5", "M6", "M7"],
    }),
    ("cummins", "Cummins", {
        "industrial": ["QSB", "QSL", "QSX"],
    }),
    ("perkins", "Perkins", {
        "industrial": ["400 Series", "1100 Series", "1200 Series"],
    }),
    ("deutz", "Deutz", {
        "industrial": ["TCD 3.6", "TCD 6.1"],
    }),
    ("volvo-penta", "Volvo Penta", {
        "marine": ["D3", "D4", "D6", "D8", "D11", "D13"],
    }),
    ("yanmar", "Yanmar", {
        "marine": ["4JH", "6LY", "8LV"],
    }),
    ("mercury", "Mercury", {
        "marine": ["Verado", "Pro XS", "FourStroke"],
    }),
    ("yamaha", "Yamaha", {
        "marine": ["F115", "F150", "F200", "F250"],
        "motorcycle": ["MT-07", "MT-09", "YZF-R1", "Tenere 700"],
        "atv": ["Grizzly", "Kodiak"],
    }),
    ("kawasaki", "Kawasaki", {
        "motorcycle": ["Ninja", "Z900", "Versys"],
    }),
    ("ducati", "Ducati", {
        "motorcycle": ["Monster", "Multistrada", "Panigale"],
    }),
    ("ktm", "KTM", {
        "motorcycle": ["Duke", "Adventure"],
    }),
    ("can-am", "Can-Am", {
        "atv": ["Outlander", "Renegade"],
    }),
    ("polaris", "Polaris", {
        "atv": ["Sportsman", "Scrambler"],
    }),
    ("yutong", "Yutong", {"bus": ["E12", "U12", "T12"]}),
    ("temsa", "TEMSA", {"bus": ["Safari", "Maraton", "Avenue"]}),
    ("irizar", "Irizar", {"bus": ["i4", "i6", "i6S", "i8"]}),
    ("wirtgen", "Wirtgen", {"construction": ["W 100", "W 200"]}),
    ("hitachi", "Hitachi", {"construction": ["ZX130", "ZX210", "ZX350"]}),
    ("piaggio", "Piaggio", {"motorcycle": ["Beverly", "Liberty", "MP3"]}),
    ("aprilia", "Aprilia", {"motorcycle": ["RSV4", "Tuono", "RS 660"]}),
)

STARTER_MAKES = tuple((slug, name, ','.join(models)) for slug, name, models in DIRECTORY)


def label_slug(name):
    latin = unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode().casefold()
    return re.sub('[^a-z0-9]+', '-', latin.replace('+', ' plus')).strip('-')


def directory_rows():
    for slug, _, groups in DIRECTORY:
        for category, names in groups.items():
            for name in names:
                yield slug, category, name, label_slug(name)
