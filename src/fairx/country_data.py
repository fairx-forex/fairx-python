"""
Vendored data from FairX.

This data is readily available to the public, including from the FairX
API, and is infrequently updated; so highly suitable for bundling for
performance. Deltas from reality are either significant enough to
warrant a dedicated release, or minor enough to wait until next release.
"""

from typing import TypedDict


class _CountryData(TypedDict):
    """Country data from FairX API"""

    locale: str  # ECMAScript locale code (<language>[-<script>][-<region>])
    currency: str  # ISO 4217 currency code
    population: int  # Population count


def country_to_currency_code(country_code: str) -> str:
    """Map an ISO 3166-1 alpha-3 country code to its ISO 4217 currency code"""
    if country_code.upper() not in COUNTRY_DATA:
        msg = f'Unknown country code: {country_code}'
        raise ValueError(msg)
    return COUNTRY_DATA[country_code.upper()]['currency'].lower()


def optim_currency_code(country_code: str) -> str:
    """Return the currency for Optim recommendations and price history."""
    # The Convert API still calculates amounts in lev and kuna. Optim
    # observations for these euro-area countries are entered in euros.
    if country_code.upper() in {'BGR', 'HRV'}:
        return 'eur'
    return country_to_currency_code(country_code)


def countries_for_currency(currency_code: str) -> list[str]:
    """Return countries whose Optim prices use the requested currency."""
    target = currency_code.lower()
    return [
        code for code in COUNTRY_DATA if optim_currency_code(code) == target
    ]


def alpha3_country_code(country_code: str) -> str | None:
    """Return the alpha-3 code for an alpha-2 or alpha-3 input, else None."""
    code = country_code.strip().upper()
    if code in COUNTRY_DATA:
        return code
    for alpha3, data in COUNTRY_DATA.items():
        if data['locale'].rsplit('-', 1)[-1] == code:
            return alpha3
    return None


COUNTRY_DATA: dict[str, _CountryData] = {
    'ABW': {'locale': 'nl-AW', 'currency': 'AWG', 'population': 107204},
    'AFG': {'locale': 'fa-AF', 'currency': 'AFN', 'population': 42647492},
    'AGO': {'locale': 'pt-AO', 'currency': 'AOA', 'population': 37885849},
    'ALB': {'locale': 'sq-AL', 'currency': 'ALL', 'population': 2745972},
    'AND': {'locale': 'ca-AD', 'currency': 'EUR', 'population': 80466},
    'ARE': {'locale': 'ar-AE', 'currency': 'AED', 'population': 9516871},
    'ARG': {'locale': 'es-AR', 'currency': 'ARS', 'population': 46654581},
    'ARM': {'locale': 'hy-AM', 'currency': 'AMD', 'population': 2777970},
    'ASM': {'locale': 'en-AS', 'currency': 'USD', 'population': 43914},
    'ATG': {'locale': 'en-AG', 'currency': 'XCD', 'population': 94298},
    'AUS': {'locale': 'en-AU', 'currency': 'AUD', 'population': 26638544},
    'AUT': {'locale': 'de-AT', 'currency': 'EUR', 'population': 9145025},
    'AZE': {'locale': 'az-Latn-AZ', 'currency': 'AZN', 'population': 10210297},
    'BDI': {'locale': 'fr-BI', 'currency': 'BIF', 'population': 13238559},
    'BEL': {'locale': 'nl-BE', 'currency': 'EUR', 'population': 11738763},
    'BEN': {'locale': 'fr-BJ', 'currency': 'XOF', 'population': 13712828},
    'BFA': {'locale': 'fr-BF', 'currency': 'XOF', 'population': 23251485},
    'BGD': {'locale': 'bn-BD', 'currency': 'BDT', 'population': 174701211},
    'BGR': {'locale': 'bg-BG', 'currency': 'BGN', 'population': 6447710},
    'BHR': {'locale': 'ar-BH', 'currency': 'BHD', 'population': 1485509},
    'BHS': {'locale': 'en-BS', 'currency': 'BSD', 'population': 412623},
    'BIH': {'locale': 'bs-BA', 'currency': 'BAM', 'population': 3210847},
    'BLR': {'locale': 'be-BY', 'currency': 'BYN', 'population': 9155978},
    'BLZ': {'locale': 'en-BZ', 'currency': 'BZD', 'population': 410825},
    'BMU': {'locale': 'en-BM', 'currency': 'BMD', 'population': 64069},
    'BOL': {'locale': 'es-BO', 'currency': 'BOB', 'population': 12388571},
    'BRA': {'locale': 'pt-BR', 'currency': 'BRL', 'population': 216422446},
    'BRB': {'locale': 'en-BB', 'currency': 'BBD', 'population': 282467},
    'BRN': {'locale': 'ms-BN', 'currency': 'BND', 'population': 452524},
    'BTN': {'locale': 'dz-BT', 'currency': 'INR', 'population': 787424},
    'BWA': {'locale': 'en-BW', 'currency': 'BWP', 'population': 2675352},
    'CAF': {'locale': 'fr-CF', 'currency': 'XAF', 'population': 5742315},
    'CAN': {'locale': 'en-CA', 'currency': 'CAD', 'population': 40097761},
    'CHE': {'locale': 'de-CH', 'currency': 'CHF', 'population': 8921981},
    'CHL': {'locale': 'es-CL', 'currency': 'CLP', 'population': 19629590},
    'CHN': {'locale': 'zh-CN', 'currency': 'CNY', 'population': 1425178782},
    'CIV': {'locale': 'fr-CI', 'currency': 'XOF', 'population': 30503031},
    'CMR': {'locale': 'fr-CM', 'currency': 'XAF', 'population': 28647293},
    'COD': {'locale': 'fr-CD', 'currency': 'CDF', 'population': 102261753},
    'COG': {'locale': 'fr-CG', 'currency': 'XAF', 'population': 6142180},
    'COL': {'locale': 'es-CO', 'currency': 'COP', 'population': 52085168},
    'COM': {'locale': 'fr-KM', 'currency': 'KMF', 'population': 852075},
    'CPV': {'locale': 'pt-CV', 'currency': 'CVE', 'population': 598682},
    'CRI': {'locale': 'es-CR', 'currency': 'CRC', 'population': 5212173},
    'CUB': {'locale': 'es-CU', 'currency': 'CUP', 'population': 11194449},
    'CUW': {'locale': 'nl-CW', 'currency': 'ANG', 'population': 191163},
    'CYM': {'locale': 'en-KY', 'currency': 'KYD', 'population': 69310},
    'CYP': {'locale': 'el-CY', 'currency': 'EUR', 'population': 1260138},
    'CZE': {'locale': 'cs-CZ', 'currency': 'CZK', 'population': 10735859},
    'DEU': {'locale': 'de-DE', 'currency': 'EUR', 'population': 84482267},
    'DJI': {'locale': 'fr-DJ', 'currency': 'DJF', 'population': 1136455},
    'DMA': {'locale': 'en-DM', 'currency': 'XCD', 'population': 73040},
    'DNK': {'locale': 'da-DK', 'currency': 'DKK', 'population': 5946952},
    'DOM': {'locale': 'es-DO', 'currency': 'DOP', 'population': 11332972},
    'DZA': {'locale': 'ar-DZ', 'currency': 'DZD', 'population': 45606480},
    'ECU': {'locale': 'es-EC', 'currency': 'USD', 'population': 18190484},
    'EGY': {'locale': 'ar-EG', 'currency': 'EGP', 'population': 112716598},
    'ERI': {'locale': 'ti-ER', 'currency': 'ERN', 'population': 3748901},
    'ESP': {'locale': 'es-ES', 'currency': 'EUR', 'population': 48059777},
    'EST': {'locale': 'et-EE', 'currency': 'EUR', 'population': 1366491},
    'ETH': {'locale': 'am-ET', 'currency': 'ETB', 'population': 126527060},
    'FIN': {'locale': 'fi-FI', 'currency': 'EUR', 'population': 5563970},
    'FJI': {'locale': 'en-FJ', 'currency': 'FJD', 'population': 936375},
    'FRA': {'locale': 'fr-FR', 'currency': 'EUR', 'population': 64756584},
    'FRO': {'locale': 'fo-FO', 'currency': 'DKK', 'population': 54000},
    'FSM': {'locale': 'en-FM', 'currency': 'USD', 'population': 114164},
    'GAB': {'locale': 'fr-GA', 'currency': 'XAF', 'population': 2436566},
    'GBR': {'locale': 'en-GB', 'currency': 'GBP', 'population': 67736802},
    'GEO': {'locale': 'ka-GE', 'currency': 'GEL', 'population': 3728282},
    'GHA': {'locale': 'en-GH', 'currency': 'GHS', 'population': 34121985},
    'GIN': {'locale': 'fr-GN', 'currency': 'GNF', 'population': 14190612},
    'GMB': {'locale': 'en-GM', 'currency': 'GMD', 'population': 2773168},
    'GNB': {'locale': 'pt-GW', 'currency': 'XOF', 'population': 2150842},
    'GNQ': {'locale': 'es-GQ', 'currency': 'XAF', 'population': 1714671},
    'GRC': {'locale': 'el-GR', 'currency': 'EUR', 'population': 10341277},
    'GRD': {'locale': 'en-GD', 'currency': 'XCD', 'population': 126183},
    'GRL': {'locale': 'kl-GL', 'currency': 'DKK', 'population': 56865},
    'GTM': {'locale': 'es-GT', 'currency': 'GTQ', 'population': 18092026},
    'GUM': {'locale': 'en-GU', 'currency': 'USD', 'population': 172952},
    'GUY': {'locale': 'en-GY', 'currency': 'GYD', 'population': 813834},
    'HKG': {'locale': 'zh-HK', 'currency': 'HKD', 'population': 7491609},
    'HND': {'locale': 'es-HN', 'currency': 'HNL', 'population': 10593798},
    'HRV': {'locale': 'hr-HR', 'currency': 'HRK', 'population': 3855600},
    'HTI': {'locale': 'fr-HT', 'currency': 'HTG', 'population': 11724763},
    'HUN': {'locale': 'hu-HU', 'currency': 'HUF', 'population': 9597085},
    'IDN': {'locale': 'id-ID', 'currency': 'IDR', 'population': 277534122},
    'IND': {'locale': 'hi-IN', 'currency': 'INR', 'population': 1428627663},
    'IRL': {'locale': 'en-IE', 'currency': 'EUR', 'population': 5149139},
    'IRN': {'locale': 'fa-IR', 'currency': 'IRR', 'population': 89172767},
    'IRQ': {'locale': 'ar-IQ', 'currency': 'IQD', 'population': 45504560},
    'ISL': {'locale': 'is-IS', 'currency': 'ISK', 'population': 383726},
    'ISR': {'locale': 'he-IL', 'currency': 'ILS', 'population': 9387021},
    'ITA': {'locale': 'it-IT', 'currency': 'EUR', 'population': 58870762},
    'JAM': {'locale': 'en-JM', 'currency': 'JMD', 'population': 2825544},
    'JOR': {'locale': 'ar-JO', 'currency': 'JOD', 'population': 11337052},
    'JPN': {'locale': 'ja-JP', 'currency': 'JPY', 'population': 123294513},
    'KAZ': {'locale': 'kk-KZ', 'currency': 'KZT', 'population': 19606633},
    'KEN': {'locale': 'sw-KE', 'currency': 'KES', 'population': 55100586},
    'KGZ': {'locale': 'ky-KG', 'currency': 'KGS', 'population': 7100800},
    'KHM': {'locale': 'km-KH', 'currency': 'KHR', 'population': 17168639},
    'KIR': {'locale': 'en-KI', 'currency': 'AUD', 'population': 131232},
    'KNA': {'locale': 'en-KN', 'currency': 'XCD', 'population': 47755},
    'KOR': {'locale': 'ko-KR', 'currency': 'KRW', 'population': 51712619},
    'KWT': {'locale': 'ar-KW', 'currency': 'KWD', 'population': 4310108},
    'LAO': {'locale': 'lo-LA', 'currency': 'LAK', 'population': 7633779},
    'LBN': {'locale': 'ar-LB', 'currency': 'LBP', 'population': 5353930},
    'LBR': {'locale': 'en-LR', 'currency': 'LRD', 'population': 5418377},
    'LBY': {'locale': 'ar-LY', 'currency': 'LYD', 'population': 6888388},
    'LCA': {'locale': 'en-LC', 'currency': 'XCD', 'population': 180251},
    'LIE': {'locale': 'de-LI', 'currency': 'CHF', 'population': 39584},
    'LKA': {'locale': 'si-LK', 'currency': 'LKR', 'population': 22037000},
    'LSO': {'locale': 'en-LS', 'currency': 'LSL', 'population': 2330318},
    'LTU': {'locale': 'lt-LT', 'currency': 'EUR', 'population': 2860002},
    'LUX': {'locale': 'fr-LU', 'currency': 'EUR', 'population': 660809},
    'LVA': {'locale': 'lv-LV', 'currency': 'EUR', 'population': 1830211},
    'MAC': {'locale': 'zh-MO', 'currency': 'MOP', 'population': 704149},
    'MAR': {'locale': 'ar-MA', 'currency': 'MAD', 'population': 37840044},
    'MCO': {'locale': 'fr-MC', 'currency': 'EUR', 'population': 36297},
    'MDA': {'locale': 'ro-MD', 'currency': 'MDL', 'population': 2600000},
    'MDG': {'locale': 'fr-MG', 'currency': 'MGA', 'population': 30325732},
    'MDV': {'locale': 'dv-MV', 'currency': 'MVR', 'population': 521457},
    'MEX': {'locale': 'es-MX', 'currency': 'MXN', 'population': 128901529},
    'MHL': {'locale': 'mh-MH', 'currency': 'USD', 'population': 41996},
    'MKD': {'locale': 'mk-MK', 'currency': 'MKD', 'population': 1836713},
    'MLI': {'locale': 'fr-ML', 'currency': 'XOF', 'population': 23293698},
    'MLT': {'locale': 'mt-MT', 'currency': 'EUR', 'population': 535064},
    'MMR': {'locale': 'my-MM', 'currency': 'MMK', 'population': 54577997},
    'MNE': {'locale': 'sr-ME', 'currency': 'EUR', 'population': 616177},
    'MNP': {'locale': 'en-MP', 'currency': 'USD', 'population': 49796},
    'MNG': {'locale': 'mn-MN', 'currency': 'MNT', 'population': 3447157},
    'MOZ': {'locale': 'pt-MZ', 'currency': 'MZN', 'population': 33897354},
    'MRT': {'locale': 'ar-MR', 'currency': 'MRU', 'population': 4862989},
    'MUS': {'locale': 'en-MU', 'currency': 'MUR', 'population': 1300557},
    'MWI': {'locale': 'en-MW', 'currency': 'MWK', 'population': 20931751},
    'MYS': {'locale': 'ms-MY', 'currency': 'MYR', 'population': 34308525},
    'NAM': {'locale': 'en-NA', 'currency': 'NAD', 'population': 2604172},
    'NCL': {'locale': 'fr-NC', 'currency': 'XPF', 'population': 292991},
    'NER': {'locale': 'fr-NE', 'currency': 'XOF', 'population': 27202843},
    'NGA': {'locale': 'en-NG', 'currency': 'NGN', 'population': 223804632},
    'NIC': {'locale': 'es-NI', 'currency': 'NIO', 'population': 7046310},
    'NLD': {'locale': 'nl-NL', 'currency': 'EUR', 'population': 17879488},
    'NOR': {'locale': 'nb-NO', 'currency': 'NOK', 'population': 5474360},
    'NPL': {'locale': 'ne-NP', 'currency': 'NPR', 'population': 30896590},
    'NRU': {'locale': 'en-NR', 'currency': 'AUD', 'population': 12780},
    'NZL': {'locale': 'en-NZ', 'currency': 'NZD', 'population': 5228100},
    'OMN': {'locale': 'ar-OM', 'currency': 'OMR', 'population': 4644384},
    'PAK': {'locale': 'ur-PK', 'currency': 'PKR', 'population': 240485658},
    'PAN': {'locale': 'es-PA', 'currency': 'PAB', 'population': 4468087},
    'PER': {'locale': 'es-PE', 'currency': 'PEN', 'population': 34352719},
    'PHL': {'locale': 'en-PH', 'currency': 'PHP', 'population': 117337368},
    'PLW': {'locale': 'en-PW', 'currency': 'USD', 'population': 18058},
    'PNG': {'locale': 'en-PG', 'currency': 'PGK', 'population': 10329931},
    'POL': {'locale': 'pl-PL', 'currency': 'PLN', 'population': 36753736},
    'PRI': {'locale': 'es-PR', 'currency': 'USD', 'population': 3205691},
    'PRK': {'locale': 'ko-KP', 'currency': 'KPW', 'population': 26160821},
    'PRT': {'locale': 'pt-PT', 'currency': 'EUR', 'population': 10247605},
    'PRY': {'locale': 'es-PY', 'currency': 'PYG', 'population': 6861524},
    'PSE': {'locale': 'ar-PS', 'currency': 'ILS', 'population': 5371230},
    'PYF': {'locale': 'fr-PF', 'currency': 'XPF', 'population': 308872},
    'QAT': {'locale': 'ar-QA', 'currency': 'QAR', 'population': 2716391},
    'ROU': {'locale': 'ro-RO', 'currency': 'RON', 'population': 19015080},
    'RUS': {'locale': 'ru-RU', 'currency': 'RUB', 'population': 144236933},
    'RWA': {'locale': 'rw-RW', 'currency': 'RWF', 'population': 14094683},
    'SAU': {'locale': 'ar-SA', 'currency': 'SAR', 'population': 36947025},
    'SDN': {'locale': 'ar-SD', 'currency': 'SDG', 'population': 48109006},
    'SEN': {'locale': 'fr-SN', 'currency': 'XOF', 'population': 17763163},
    'SGP': {'locale': 'en-SG', 'currency': 'SGD', 'population': 5917648},
    'SLB': {'locale': 'en-SB', 'currency': 'SBD', 'population': 740424},
    'SLE': {'locale': 'en-SL', 'currency': 'SLL', 'population': 8791092},
    'SLV': {'locale': 'es-SV', 'currency': 'USD', 'population': 6364943},
    'SMR': {'locale': 'it-SM', 'currency': 'EUR', 'population': 33642},
    'SOM': {'locale': 'so-SO', 'currency': 'SOS', 'population': 18143378},
    'SRB': {'locale': 'sr-RS', 'currency': 'RSD', 'population': 6664449},
    'SSD': {'locale': 'en-SS', 'currency': 'SSP', 'population': 11088796},
    'STP': {'locale': 'pt-ST', 'currency': 'STN', 'population': 231856},
    'SUR': {'locale': 'nl-SR', 'currency': 'SRD', 'population': 623236},
    'SVK': {'locale': 'sk-SK', 'currency': 'EUR', 'population': 5460185},
    'SVN': {'locale': 'sl-SI', 'currency': 'EUR', 'population': 2120937},
    'SWE': {'locale': 'sv-SE', 'currency': 'SEK', 'population': 10612086},
    'SWZ': {'locale': 'en-SZ', 'currency': 'SZL', 'population': 1210822},
    'SXM': {'locale': 'en-SX', 'currency': 'ANG', 'population': 44175},
    'SYC': {'locale': 'fr-SC', 'currency': 'SCR', 'population': 107660},
    'SYR': {'locale': 'ar-SY', 'currency': 'SYP', 'population': 23227014},
    'TCA': {'locale': 'en-TC', 'currency': 'USD', 'population': 46062},
    'TCD': {'locale': 'fr-TD', 'currency': 'XAF', 'population': 18278568},
    'TGO': {'locale': 'fr-TG', 'currency': 'XOF', 'population': 9053799},
    'THA': {'locale': 'th-TH', 'currency': 'THB', 'population': 71801279},
    'TJK': {'locale': 'tg-Cyrl-TJ', 'currency': 'TJS', 'population': 10143543},
    'TKM': {'locale': 'tk-TM', 'currency': 'TMT', 'population': 6516100},
    'TLS': {'locale': 'pt-TL', 'currency': 'USD', 'population': 1360596},
    'TON': {'locale': 'to-TO', 'currency': 'TOP', 'population': 107773},
    'TTO': {'locale': 'en-TT', 'currency': 'TTD', 'population': 1534937},
    'TUN': {'locale': 'ar-TN', 'currency': 'TND', 'population': 12458223},
    'TUR': {'locale': 'tr-TR', 'currency': 'TRY', 'population': 85816199},
    'TUV': {'locale': 'en-TV', 'currency': 'AUD', 'population': 11312},
    'TWN': {'locale': 'zh-TW', 'currency': 'TWD', 'population': 23923276},
    'TZA': {'locale': 'sw-TZ', 'currency': 'TZS', 'population': 67438106},
    'UGA': {'locale': 'en-UG', 'currency': 'UGX', 'population': 48582334},
    'UKR': {'locale': 'uk-UA', 'currency': 'UAH', 'population': 37000000},
    'URY': {'locale': 'es-UY', 'currency': 'UYU', 'population': 3423108},
    'USA': {'locale': 'en-US', 'currency': 'USD', 'population': 339996563},
    'UZB': {'locale': 'uz-Latn-UZ', 'currency': 'UZS', 'population': 36361943},
    'VCT': {'locale': 'en-VC', 'currency': 'XCD', 'population': 103698},
    'VEN': {'locale': 'es-VE', 'currency': 'VES', 'population': 28838499},
    'VGB': {'locale': 'en-VG', 'currency': 'USD', 'population': 31538},
    'VIR': {'locale': 'en-VI', 'currency': 'USD', 'population': 99465},
    'VNM': {'locale': 'vi-VN', 'currency': 'VND', 'population': 99497680},
    'VUT': {'locale': 'bi-VU', 'currency': 'VUV', 'population': 334506},
    'WSM': {'locale': 'en-WS', 'currency': 'WST', 'population': 225681},
    'XKX': {'locale': 'sq-XK', 'currency': 'EUR', 'population': 1775378},
    'YEM': {'locale': 'ar-YE', 'currency': 'YER', 'population': 34449825},
    'ZAF': {'locale': 'en-ZA', 'currency': 'ZAR', 'population': 60414495},
    'ZMB': {'locale': 'en-ZM', 'currency': 'ZMW', 'population': 20569737},
    'ZWE': {'locale': 'en-ZW', 'currency': 'ZWG', 'population': 16665409},
}
