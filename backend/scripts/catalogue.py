"""Illustrative INR prices, not retail quotes."""

CATEGORIES = {
    "Smartphones": """
Samsung Galaxy S24 54999
OnePlus Nord CE4 24999
Apple iPhone 15 59999
Xiaomi Redmi Note 13 16999
Samsung Galaxy A55 37999
Apple iPhone 16 69999
OnePlus 12R 39999
Google Pixel 8a 42999
Motorola Edge 50 Fusion 22999
Nothing Phone 2a 23999""",
    "Laptops": """
Dell Inspiron 15 52990
HP Pavilion 14 62990
Lenovo IdeaPad Slim 3 42990
Asus Vivobook 15 47990
Apple MacBook Air M2 79990
Acer Aspire 5 48990
Lenovo Legion 5 98990
HP Victus 15 67990
Asus TUF Gaming F15 74990
Dell XPS 13 124990""",
    "Audio": """
Sony WH-1000XM5 26990
JBL Flip 6 9999
boAt Airdopes 141 1299
Apple AirPods Pro 2 21999
Samsung Galaxy Buds FE 5999
Sony SRS-XB100 3999
JBL Tune 510BT 2999
boAt Rockerz 450 1499""",
    "Wearables": """
Apple Watch SE 24900
Samsung Galaxy Watch6 19999
Noise ColorFit Pro 4 3499
Fitbit Charge 6 12999
Garmin Forerunner 55 15999
Amazfit Bip 5 6499
Xiaomi Smart Band 7 3999""",
    "Accessories": """
Anker PowerCore 10000 2299
Belkin BoostCharge 20W 1499
Xiaomi Power Bank 3i 1799
Apple USB-C Adapter 20W 1900
Samsung Travel Adapter 25W 1299
SanDisk Ultra 128GB 999
Kingston DataTraveler Exodia 64GB 599
Anker PowerLine III USB-C 899""",
    "Computer peripherals": """
Logitech MX Master 3S 8999
Dell P2422H 14999
HP 150 Wired Mouse 499
Logitech K380 2799
Samsung Odyssey G5 23999
Razer DeathAdder Essential 1499
Lenovo 300 USB Keyboard 699""",
}


def catalogue():
    for category, rows in CATEGORIES.items():
        for row in rows.strip().splitlines():
            name, price = row.rsplit(" ", 1)
            yield category, name, int(price)
