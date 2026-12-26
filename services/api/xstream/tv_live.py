"""Live TV and membership layouts shared by Roku and Android TV."""

import re
import unicodedata
from functools import lru_cache

from .tv import (
    BOLD,
    DISPLAY,
    LINK,
    MUTED,
    PINK,
    RED,
    SEMI,
    SURFACE,
    WHITE,
    WINE,
    art,
    change_action,
    go,
)

GROUPS = [
    ("all", "Todos los canales", "television-simple", ""),
    ("favorites", "Favoritos", "star", ""),
    ("recent", "Recientes", "clock-counter-clockwise", ""),
    (
        "sport",
        "Deportes",
        "lightning",
        r"sport|futbol|deport|espn|nba|mlb|fifa|liga |nfl|tennis|dazn|golf",
    ),
    (
        "cinema",
        "Cine y series",
        "film-slate",
        r"cine|movie|axn|hbo|paramount|universal|film|series|cinema|tnt|warner|amc|star channel",
    ),
    ("news", "Noticias", "broadcast", r"notici|news|cnn|24 horas|informativ|euronews"),
    (
        "kids",
        "Infantil",
        "baby",
        r"kids|nick|disney|cartoon|baby|infantil|toon|paka paka",
    ),
    ("music", "Música", "play", r"music|mtv|bandamax|telehit|vh1|ritmo"),
    ("loop", "24/7", "monitor-play", r"24/7|24x7"),
]


@lru_cache(maxsize=8192)  # Cada búsqueda repasa todos los nombres; la guía admite hasta 5.000.
def plain(s):
    return "".join(
        x
        for x in unicodedata.normalize("NFD", s.casefold())
        if not unicodedata.combining(x)
    )


def draw_guide(v):
    home = v.page == "0201"
    search = v.page == "0303"
    source = v.live.get("items", [])
    if not source:
        return v.message(
            "TV en vivo",
            "La guía no respondió. Vuelve a intentarlo.",
            go("0201", "replace"),
            "Reintentar",
        )
    shelf = {}
    if v.user:
        with v.app.store.db() as db:
            shelf = {
                a: (b, c)
                for a, b, c in db.execute(
                    "SELECT channel, favorite, watched FROM live_shelf WHERE user_id=?",
                    (v.user["user_id"],),
                )
            }
    by_key = {c["channelKey"]: c for c in source}
    keys = list(by_key)
    numbers = v.app.guide_numbers
    recent = sorted(
        (k for k in keys if k in shelf and shelf[k][1]), key=lambda k: -shelf[k][1]
    )
    favorites = {k for k in keys if k in shelf and shelf[k][0]}
    # La portada abre sola este canal: mejor uno que se vea que el último, si se quedó sin señal.
    current = (
        v.s.tuned
        if v.s.tuned in by_key
        else next((k for k in recent + keys if "off" not in by_key[k]), (recent or keys)[0])
    )
    group = "all" if home or search else v.s.item or "all"
    if search:
        needle = plain(v.s.q.strip())
        keys = [
            k
            for k in keys
            if needle in plain(by_key[k]["name"]) or needle == str(numbers[k])
        ]
    elif group == "favorites":
        keys = [k for k in keys if k in favorites]
    elif group == "recent":
        keys = recent
    elif group != "all":
        pattern = next((r for key, _, _, r in GROUPS if key == group), "")
        keys = [k for k in keys if re.search(pattern, plain(by_key[k]["name"]))]
    size = 7 if home else 9
    start = min(v.s.offset, (max(0, len(keys) - 1) // size) * size)
    if (v.s.origin == "0201" or (home and not v.s.origin)) and current in keys:
        start = keys.index(current) // size * size
    visible = keys[start : start + size]

    def tune(key):
        action = v.stream_action(by_key[key], "live")
        return (
            dict(action, number=numbers[key], logo=art(by_key[key]), guide=True)
            if v.user
            else action
        )

    v.broadcast = {
        "liveGuide": True,
        "preview": tune(current) if v.user else None,
        "window": [438, 210, 944, 531] if home else [0, 0, 1920, 1080],
    }
    label = by_key[current]["name"].strip()
    if home:
        v.rect(438, 741, 944, 83, SURFACE)
        v.rect(459, 762, 128, 41, RED)
        v.label(459, 762, 128, 41, "EN VIVO", 22, WHITE, BOLD, "center")
        v.label(
            610,
            750,
            670,
            65,
            label if v.user else "Vincula tu cuenta para ver TV",
            31,
            WHITE,
            SEMI,
        )
        v.image(1311, 759, 44, 44, "corners-out")
        v.hit(
            "guide",
            438,
            210,
            944,
            614,
            tune(current),
            right="channel0",
            left="nav1",
            up="tool0",
            down="guideAll",
        )
        if not v.user:
            v.rect(438, 210, 944, 531, SURFACE)
            v.image(735, 389, 350, 90, "logo")
            v.label(
                479,
                526,
                864,
                52,
                "Pulsa OK para vincular tu TV",
                30,
                MUTED,
                BOLD,
                "center",
            )
        for k, x, w, title, ic, target in [
            (
                "guideAll",
                438,
                300,
                "Guía",
                "television-simple",
                go("0302", origin="0201"),
            ),
            ("stars", 756, 306, "Favoritos", "star", go("0302", item="favorites")),
            ("find", 1080, 302, "Buscar", "magnifying-glass", go("0303")),
        ]:
            v.button(k, x, 855, w, 84, title, target, ic, up="guide")
        x, y, width, step = 1410, 210, 400, 88
        v.label(
            438,
            952,
            938,
            44,
            "OK   Pantalla completa      ·      Menú   Guardar canal",
            24,
            MUTED,
        )
    else:
        v.rect(0, 0, 1920, 1080, "00000030")
        v.rect(0, 0, 405, 1080, "09090BF5")
        v.image(70, 53, 215, 55, "logo")
        v.button(
            "find",
            56,
            156,
            315,
            65,
            "Buscar",
            go("0303", "replace"),
            "magnifying-glass",
            search,
            25,
            right="key0" if search else "channel0",
        )
        for i, (name, title, ic, _) in enumerate(GROUPS):
            v.button(
                "g" + str(i),
                56,
                238 + 77 * i,
                315,
                63,
                title,
                go("0302", "replace", item=name),
                ic,
                not search and group == name,
                24,
                right="key0" if search else "channel0",
            )
        v.button(
            "private",
            56,
            946,
            315,
            66,
            "Área privada",
            go("0809") if v.user else LINK,
            "lock",
            size=24,
        )
        x, y, width, step = (1034 if search else 438), 142, 566, 86
        if search:
            v.rect(405, 0, 595, 1080, "111116F5")
            v.label(465, 67, 490, 62, "Buscar canal", 36, WHITE, SEMI)
            v.rect(465, 161, 474, 76, WINE)
            v.label(
                486,
                161,
                432,
                76,
                v.s.q or "Nombre o número",
                29,
                WHITE if v.s.q else MUTED,
            )
            for i, ch in enumerate("ABCDEFGHIJKLMNÑOPQRSTUVWXYZ0123456789"):
                v.button(
                    "key" + str(i),
                    465 + i % 6 * 80,
                    272 + i // 6 * 81,
                    70,
                    67,
                    ch,
                    {"op": "edit", "value": ch},
                    size=28,
                    **({"right": "channel0"} if i % 6 == 5 and keys else {}),
                )
            for i, (title, value) in enumerate(
                [("Espacio", " "), ("Borrar", "erase"), ("Limpiar", "clear")]
            ):
                v.button(
                    "edit" + str(i),
                    465 + i * 161,
                    854,
                    150,
                    67,
                    title,
                    {"op": "edit", "value": value},
                    size=23,
                )
            v.label(465, 944, 490, 60, "Derecha para ir a los resultados", 23, MUTED)
        v.rect(x - 33, 0, width + 68, 1080, "101016EF")
        title = (
            "Resultados"
            if search
            else next((t for k, t, _, _ in GROUPS if k == group), "Canales")
        )
        v.label(x, 40, 420, 70, title, 34, WHITE, SEMI)
        v.label(x + 414, 40, 150, 70, str(len(keys)), 28, PINK, BOLD, "right")
        if not keys:
            v.image(
                x + 240,
                365,
                84,
                84,
                "star" if group == "favorites" else "magnifying-glass",
            )
            empty = "Sin resultados" if search else "Aún no hay canales"
            v.label(x, 488, width, 61, empty, 31, WHITE, SEMI, "center")
            text = (
                "Prueba con otro nombre."
                if search
                else "Usa Menú sobre un canal para marcarlo como favorito."
                if group == "favorites"
                else "Los canales que veas aparecerán aquí."
            )
            v.label(x + 32, 568, width - 64, 114, text, 25, MUTED, BOLD, "center")
        v.label(
            x, 1007, width, 42, "OK   Ver canal      ·      Menú   Favorito", 23, MUTED
        )
    for i, key in enumerate(visible):
        c = by_key[key]
        off = "off" in c
        selected = current == key
        yy = y + i * step
        v.rect(x, yy, width, step - 11, WINE if selected else "25252D")
        if selected:
            v.rect(x, yy, 6, step - 11, RED)
        v.label(
            x + 9,
            yy,
            61,
            step - 11,
            str(numbers[key]),
            21,
            WHITE if selected else MUTED,
            BOLD,
            "center",
        )
        v.image(x + 75, yy + 11, 65, 52, art(c) or "broadcast")
        v.label(
            x + 154,
            yy,
            width - (322 if off else 192),
            step - 11,
            c["name"].strip(),
            23 if home else 27,
            MUTED if off else WHITE,
            BOLD,
        )
        if off:
            v.label(
                x + width - 165,
                yy,
                125,
                step - 11,
                "Sin señal",
                20,
                PINK,
                BOLD,
                "right",
            )
        if key in favorites:
            v.image(x + width - 35, yy + 24, 27, 27, "star-active")
        v.hit(
            "channel" + str(i),
            x,
            yy,
            width,
            step - 11,
            tune(key),
            left="guide"
            if home
            else "key5"
            if search
            else "g" + str(next((j for j, g in enumerate(GROUPS) if g[0] == group), 0)),
            **(
                {"down": "next"}
                if i == len(visible) - 1 and start + size < len(keys)
                else {}
            ),
        )
        v.controls[-1]["favorite"] = change_action("channel", key) if v.user else LINK
    for k, delta, title, xx in [
        ("prev", -size, "Anterior", x),
        ("next", size, "Siguiente", x + width // 2 + 7),
    ]:
        if 0 <= start + delta < len(keys):
            v.button(
                k,
                xx,
                856 if home else 927,
                width // 2 - 7,
                68,
                title,
                v.state(v.page, "replace", offset=start + delta, origin="0302"),
                size=23,
                up="channel" + str(len(visible) - 1),
                down="@ok" if delta > 0 else k,
            )
    v.focus = (
        "guide"
        if home
        else "key0"
        if search
        else "channel" + str(visible.index(current) if current in visible else 0)
    )
    if not keys and not search:
        v.focus = "g1" if group == "favorites" else "g2"


def membership(v, plans):
    account = v.user
    current = account["plan"] if account else ""
    selected = next((p for p in plans if p["id"] == v.s.item), None)
    if selected:
        p = selected
        v.rect(528, 322, 1236, 630, SURFACE)
        v.rect(528, 322, 8, 630, RED)
        v.image(597, 402, 454, 454, "/api/v1/tv/share.png?plan=" + p["id"])
        v.label(1108, 387, 610, 45, "SUSCRIPCIÓN MENSUAL", 23, PINK, BOLD)
        v.label(1108, 449, 600, 72, p["name"], 52, WHITE, DISPLAY)
        v.label(
            1108,
            532,
            620,
            54,
            "USD " + p["price"].replace(".", ",") + " / mes",
            34,
            WHITE,
            BOLD,
        )
        v.label(
            1108,
            599,
            620,
            66,
            p["quality"]
            + "   ·   "
            + str(p["screens"])
            + " pantalla"
            + ("s" if p["screens"] > 1 else ""),
            26,
            MUTED,
        )
        v.label(
            1108,
            678,
            577,
            112,
            "Escanea el QR con tu celular. Confirma tu cuenta y revisa el pago en Xstream.",
            26,
        )
        v.label(
            599, 870, 450, 43, "Vista previa · Sin cobros", 23, MUTED, BOLD, "center"
        )
        v.button(
            "plans", 1108, 817, 482, 78, "Cambiar plan", go("0802", "replace"), "crown"
        )
        v.focus = "plans"
        return
    v.label(
        528,
        309,
        1250,
        65,
        "Tu plan   ·   " + current if current else "Elige cómo quieres ver Xstream",
        32,
        WHITE,
        SEMI,
    )
    for i, p in enumerate(plans):
        x = 528 + i * 422
        active = p["name"].casefold() == current.casefold()
        v.rect(x, 405, 398, 492, WINE if active else SURFACE)
        v.rect(x, 405, 398, 6, RED if active else "373740")
        v.image(x + 32, 443, 55, 55, ["user-circle", "house", "crown"][i])
        if active:
            v.label(x + 143, 438, 216, 64, "PLAN ACTUAL", 22, PINK, BOLD, "right")
        v.label(x + 30, 523, 340, 62, p["name"], 39, WHITE, DISPLAY)
        v.label(
            x + 30,
            600,
            340,
            57,
            "USD " + p["price"].replace(".", ",") + " / mes",
            29,
            WHITE,
            BOLD,
        )
        v.label(x + 30, 681, 340, 48, p["quality"], 27, MUTED)
        v.label(
            x + 30,
            730,
            340,
            47,
            str(p["screens"]) + " pantalla" + ("s" if i else ""),
            26,
            MUTED,
        )
        v.button(
            "plan" + str(i),
            x + 26,
            794,
            346,
            74,
            "Ver código QR",
            go("0802", "replace", item=p["id"]),
            "devices",
            size=25,
        )
    v.focus = "plan" + str(
        next((i for i, p in enumerate(plans) if p["name"] == current), 0)
    )
    v.label(
        528,
        934,
        1210,
        55,
        "Escanea desde el celular para consultar el pago. Vista previa sin cargos.",
        24,
        MUTED,
    )
