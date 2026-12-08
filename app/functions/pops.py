POPS = {
    'acklnzl1': ('Auckland', 'New Zealand'),
    'ashnvax2': ('Ashburn', 'United States'),
    'atlagax1': ('Atlanta', 'United States'),
    'bgtacol1': ('Bogotá', 'Colombia'),
    'bnssarg1': ('Buenos Aires', 'Argentina'),
    'brseaus1': ('Brisbane', 'Australia'),
    'chcoilx1': ('Chicago', 'United States'),
    'chrhnzl1': ('Christchurch', 'New Zealand'),
    'clgycan1': ('Calgary', 'Canada'),
    'dhkabgd1': ('Dhaka', 'Bangladesh'),
    'dkrrsen1': ('Dakar', 'Senegal'),
    'dllstxx1': ('Dallas', 'United States'),
    'dnvrcox1': ('Denver', 'United States'),
    'dohaqat1': ('Doha', 'Qatar'),
    'drwnaus1': ('Darwin', 'Australia'),
    'frntdeu1': ('Frankfurt', 'Germany'),
    'frtabra1': ('Fortaleza', 'Brazil'),
    'gtmygtm1': ('Guatemala City', 'Guatemala'),
    'jhngzaf1': ('Johannesburg', 'South Africa'),
    'kllrmys1': ('Kuala Lumpur', 'Malaysia'),
    'kmpauga1': ('Kampala', 'Uganda'),
    'knsymox1': ('Kansas City', 'United States'),
    'lgosnga1': ('Lagos', 'Nigeria'),
    'limaper1': ('Lima', 'Peru'),
    'lndngbr1': ('London', 'United Kingdom'),
    'lsancax1': ('Los Angeles', 'United States'),
    'mdrdesp1': ('Madrid', 'Spain'),
    'mlbeaus1': ('Melbourne', 'Australia'),
    'mlnnita1': ('Milan', 'Italy'),
    'mmmiflx1': ('Miami', 'United States'),
    'mnlaphl1': ('Manila', 'Philippines'),
    'mntlcan1': ('Montreal', 'Canada'),
    'mplsmnx1': ('Minneapolis', 'United States'),
    'msctomn1': ('Muscat', 'Oman'),
    'nrbiken1': ('Nairobi', 'Kenya'),
    'nwyynyx1': ('New York', 'United States'),
    'prthaus1': ('Perth', 'Australia'),
    'qrtomex1': ('Querétaro', 'Mexico'),
    'sfiabgr1': ('Sofia', 'Bulgaria'),
    'sltyutx1': ('Salt Lake City', 'United States'),
    'sngesgp1': ('Singapore', 'Singapore'),
    'snjecax1': ('San Jose', 'United States'),
    'sntochl1': ('Santiago', 'Chile'),
    'splobra1': ('São Paulo', 'Brazil'),
    'stcmswe1': ('Stockholm', 'Sweden'),
    'sttlwax1': ('Seattle', 'United States'),
    'sydyaus1': ('Sydney', 'Australia'),
    'tkyojpn1': ('Tokyo', 'Japan'),
    'tmpeazx1': ('Tempe', 'United States'),
    'trnocan1': ('Toronto', 'Canada'),
    'wrswpol1': ('Warsaw', 'Poland'),
}


def popCity(code):
    return POPS[code][0] if code in POPS else code


def popPlace(code):
    if code not in POPS:
        return code
    city, country = POPS[code]
    return city if city == country else f'{city}, {country}'
