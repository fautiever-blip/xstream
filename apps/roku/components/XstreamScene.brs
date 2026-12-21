sub init()
    m.origin = "https://ogcorps.com"
    m.authOrigin = m.origin
    args = CreateObject("roAppInfo")
    configured = args.GetValue("xstream_auth_origin")
    if configured <> "" then m.authOrigin = configured
    m.video = m.top.FindNode("video")
    m.catalogView = m.top.FindNode("catalogView")
    m.catalogContent = m.top.FindNode("catalogContent")
    m.catalogFocus = m.top.FindNode("catalogFocus")
    m.generation = 0
    m.detailView = m.top.FindNode("detailView")
    m.modal = m.top.FindNode("modalView")
    m.menu = [
        { label: "Inicio", icon: "house", kind: "movie", genre: "" }
        { label: "Películas", icon: "film-slate", kind: "movie", genre: "" }
        { label: "Series", icon: "film-strip", kind: "teleplay", genre: "" }
        { label: "Animados", icon: "lightning", kind: "all", genre: "Animation" }
        { label: "Infantil", icon: "baby", kind: "all", genre: "Family" }
        { label: "Mi lista", icon: "bookmark", kind: "all", genre: "" }
        { label: "Ajustes", icon: "gear", kind: "", genre: "" }
    ]
    m.section = 0
    m.menuFocus = 0
    m.zone = "cards"
    m.screen = "catalog"
    m.offset = 0
    m.pageSize = 13
    m.total = 0
    m.q = ""
    m.items = []
    m.catalogStatus = ""
    m.cardIndex = 0
    m.reqs = {}
    m.registry = CreateObject("roRegistrySection", "xstream")
    m.key = m.registry.Read("deviceKey")
    m.saved = ParseJson(m.registry.Read("saved"))
    if m.saved = invalid then m.saved = {}
    m.clock = CreateObject("roTimespan")
    m.started = false
    m.video.ObserveField("state", "videoChanged")
    timer = m.top.FindNode("heartbeat")
    timer.ObserveField("fire", "heartbeat")
    timer.control = "start"
    m.pollTimer = m.top.FindNode("linkTimer")
    m.pollTimer.ObserveField("fire", "pollLink")
    m.top.SetFocus(true)
    renderCatalog()
    loadPage()
    callApi("runtime", "/api/v1/runtime", "configuredRuntime")
    heartbeat()
end sub

sub configuredRuntime(event)
    m.reqs.runtime = invalid
    r = event.GetData()
    if r.status <> 200 or r.data = invalid then return
    value = text(r.data.authOrigin)
    if value = m.origin or value = m.origin + ":8443" then m.authOrigin = value
    heartbeat()
end sub

function shape(parent, x, y, w, h, color) as Object
    node = parent.CreateChild("Rectangle")
    node.translation = [x, y]
    node.width = w
    node.height = h
    node.color = color
    return node
end function

function label(parent, value, x, y, w, h, size, fontName = "DMSans-Medium", color = "0xFAFAFCFF") as Object
    node = parent.CreateChild("Label")
    node.translation = [x, y]
    node.width = w
    node.height = h
    node.text = value
    node.color = color
    font = CreateObject("roSGNode", "Font")
    font.uri = "pkg:/fonts/" + fontName + ".ttf"
    font.size = size
    node.font = font
    return node
end function

function image(parent, uri, x, y, w, h, mode = "scaleToZoom") as Object
    node = parent.CreateChild("Poster")
    node.translation = [x, y]
    node.width = w
    node.height = h
    node.loadDisplayMode = mode
    node.uri = uri
    return node
end function

sub clear(parent)
    count = parent.GetChildCount()
    if count > 0 then parent.RemoveChildrenIndex(count, 0)
end sub

function text(value) as String
    if Type(value) = "String" or Type(value) = "roString" then return value
    return ""
end function

function printable(value) as String
    if value = invalid then return ""
    if text(value) <> "" then return text(value)
    return value.ToStr()
end function

function artwork(item, wide) as String
    if Type(item.posterList) <> "roArray" then return ""
    choices = ["icon", "poster", "stage"]
    if wide then choices = ["poster", "stage", "icon"]
    for each kind in choices
        for each entry in item.posterList
            url = text(entry.fileUrl)
            if entry.fileType = kind and Left(url, 8) = "https://" then return url
        end for
    end for
    return ""
end function

sub frame(parent, x, y, w, h)
    shape(parent, x - 8, y - 8, w + 16, 5, "0xFAFAFCFF")
    shape(parent, x - 8, y + h + 3, w + 16, 5, "0xFAFAFCFF")
    shape(parent, x - 8, y - 3, 5, h + 6, "0xFAFAFCFF")
    shape(parent, x + w + 3, y - 3, 5, h + 6, "0xFAFAFCFF")
end sub

sub paintCard(parent, item, index, x, y, w, h, wide)
    shape(parent, x, y, w, h, "0x19191EFF")
    image(parent, artwork(item, wide), x, y, w, h)
    if wide
        shape(parent, x, y + h - 74, w, 74, "0x09090BC9")
        label(parent, text(item.name), x + 22, y + h - 70, w - 42, 42, 30, "Sora-Bold")
        score = printable(item.score)
        if score <> "" then label(parent, "★ " + score, x + 22, y + h - 32, w - 42, 29, 20, "DMSans-Bold", "0xFFCA62FF")
    else
        label(parent, text(item.name), x, y + h + 6, w, 39, 22)
    end if
end sub

sub renderCatalog()
    rowShift = 0
    if m.cardIndex >= 6 and m.zone = "cards" then rowShift = 210
    key = [m.section, m.offset, m.q, m.items.Count(), rowShift, m.catalogStatus, m.generation]
    signature = FormatJson(key)
    redrawCatalogFocus(rowShift)
    if signature = m.catalogSignature then return
    m.catalogSignature = signature
    clear(m.catalogContent)
    p = m.catalogContent
    image(p, "pkg:/images/logo.png", 132, 91, 240, 61, "scaleToFit")
    image(p, "pkg:/images/magnifying-glass.png", 1095, 100, 42, 42, "scaleToFit")
    searchTitle = "Buscar"
    if m.q <> "" then searchTitle = m.q
    label(p, searchTitle, 1150, 103, 315, 52, 29, "DMSans-Bold")
    image(p, "pkg:/images/avatar.png", 1660, 91, 60, 60, "scaleToFit")
    for i = 0 to m.menu.Count() - 1
        section = m.menu[i]
        y = 207 + i * 84
        if i = m.menu.Count() - 1 then y = 891
        if i = m.section
            shape(p, 105, y, 285, 72, "0x370E1BFF")
            shape(p, 105, y, 6, 72, "0xD60836FF")
        end if
        image(p, "pkg:/images/" + section.icon + ".png", 133, y + 13, 45, 45, "scaleToFit")
        label(p, section.label, 198, y + 11, 185, 50, 30)
    end for
    shape(p, 135, 854, 224, 2, "0x2A2A31FF")
    if m.items.Count() = 0
        label(p, m.catalogStatus, 438, 205, 1200, 86, 32, "Sora-SemiBold")
        return
    end if
    for i = 0 to m.items.Count() - 1
        if i < 2
            x = 438 + 696 * i : y = 204 - rowShift
            if y >= 0 then paintCard(p, m.items[i], i, x, y, 672, 378, true)
        else if i < 6
            x = 438 + 348 * (i - 2) : y = 606 - rowShift
            paintCard(p, m.items[i], i, x, y, 324, 183, true)
        else
            x = 438 + 198 * (i - 6) : y = 882 - rowShift
            paintCard(p, m.items[i], i, x, y, 180, 255, false)
        end if
    end for
    shape(p, 438, 826 - rowShift, 6, 35, "0xD60836FF")
    label(p, "Explora " + LCase(m.menu[m.section].label), 466, 816 - rowShift, 700, 55, 36, "Sora-SemiBold")
    pg = StrI(Int(m.offset / m.pageSize) + 1).Trim()
    label(p, "Página " + pg + "  ·  Avance/Pausa rápida", 1300, 817 - rowShift, 530, 50, 24, "DMSans-Medium", "0xCBCBD3FF")
    if m.catalogStatus <> "" then label(p, m.catalogStatus, 438, 153, 1270, 45, 24, "DMSans-Medium", "0xFFCA62FF")
end sub

sub redrawCatalogFocus(rowShift)
    clear(m.catalogFocus)
    if m.zone = "header"
        frame(m.catalogFocus, 1086, 95, 460, 57)
    else if m.zone = "menu"
        y = 207 + m.menuFocus * 84
        if m.menuFocus = m.menu.Count() - 1 then y = 891
        frame(m.catalogFocus, 105, y, 285, 72)
    else if m.cardIndex < m.items.Count()
        i = m.cardIndex
        if i < 2
            frame(m.catalogFocus, 438 + 696 * i, 204 - rowShift, 672, 378)
        else if i < 6
            frame(m.catalogFocus, 438 + 348 * (i - 2), 606 - rowShift, 324, 183)
        else
            frame(m.catalogFocus, 438 + 198 * (i - 6), 882 - rowShift, 180, 255)
        end if
    end if
end sub

sub callApi(id, path, callback, data = invalid, key = "", auth = false, query = "")
    if m.reqs[id] <> invalid then return
    task = CreateObject("roSGNode", "XstreamApi")
    origin = m.origin
    if auth then origin = m.authOrigin
    task.url = origin + path
    task.query = query
    task.bearer = key
    if data <> invalid then task.jsonBody = FormatJson(data)
    task.ObserveField("result", callback)
    m.reqs[id] = task
    task.control = "run"
end sub

sub loadPage()
    if m.reqs.catalog <> invalid then return
    m.generation = m.generation + 1
    m.items = []
    m.catalogStatus = "Cargando catálogo…"
    renderCatalog()
    section = m.menu[m.section]
    if section.icon = "gear"
        m.catalogStatus = "Pulsa OK o ✱ para vincular con el iPhone."
        renderCatalog()
        return
    end if
    if section.icon = "bookmark"
        for each id in m.saved
            if m.items.Count() < 13 then m.items.Push(m.saved[id])
        end for
        m.total = m.items.Count()
        m.catalogStatus = ""
        if m.items.Count() = 0 then m.catalogStatus = "Todavía no tienes favoritos."
        renderCatalog()
        return
    end if
    ' La búsqueda consulta todo el catálogo (películas, series y animados), no
    ' solo la sección activa, para que encontrar por reparto o dirección sea útil.
    kind = section.kind
    if m.q <> "" then kind = "all"
    path = "/api/v1/catalog?type=" + kind + "&limit=13&offset=" + m.offset.ToStr() + "&sort=recent"
    if section.genre <> "" and m.q = "" then path = path + "&genre=" + section.genre
    if m.q <> "" then path = path + "&q="
    callApi("catalog", path, "catalogLoaded", invalid, "", false, m.q)
end sub

sub catalogLoaded(event)
    m.reqs.catalog = invalid
    response = event.GetData()
    if response.status <> 200 or response.data = invalid
        m.catalogStatus = "No se pudo cargar. Pulsa OK para reintentar."
    else
        m.items = response.data.items
        m.total = response.data.total
        m.catalogStatus = ""
        if m.items.Count() = 0 then m.catalogStatus = "No encontramos títulos."
    end if
    m.cardIndex = 0
    renderCatalog()
end sub

sub showDetail(item)
    m.item = item
    m.screen = "detail"
    m.actionIndex = 0
    m.suggestionIndex = -1
    m.episode = 1
    m.episodeCount = Val(printable(item.updateCount))
    if m.episodeCount < 1 then m.episodeCount = Val(printable(item.volumnCount))
    m.suggestions = []
    for each candidate in m.items
        if candidate.contentId <> item.contentId and m.suggestions.Count() < 7 then m.suggestions.Push(candidate)
    end for
    m.catalogView.visible = false
    m.detailView.visible = true
    renderDetail()
end sub

sub renderDetail()
    clear(m.detailView)
    p = m.detailView
    item = m.item
    label(p, text(item.name), 192, 96, 750, 78, 54, "Sora-Bold")
    subtitle = text(item.originalCountry) + "  " + text(item.releaseTime) + "     ★ " + printable(item.score)
    label(p, subtitle.Trim(), 192, 177, 730, 44, 28, "DMSans-SemiBold", "0xFFCA62FF")
    label(p, "Género", 192, 236, 140, 45, 27, "DMSans-Bold", "0xB6B6C1FF")
    label(p, text(item.tags), 336, 236, 600, 45, 27)
    label(p, "Director", 192, 296, 140, 45, 27, "DMSans-Bold", "0xB6B6C1FF")
    label(p, text(item.director), 336, 296, 600, 45, 27)
    label(p, "Reparto", 192, 347, 140, 45, 27, "DMSans-Bold", "0xB6B6C1FF")
    label(p, text(item.actorDisplay), 336, 347, 600, 45, 27)
    label(p, "Sinopsis", 192, 400, 140, 45, 27, "DMSans-Bold", "0xB6B6C1FF")
    description = text(item.description)
    if description = "" then description = text(item.introduction)
    blurb = label(p, description, 336, 402, 575, 113, 27, "DMSans-Medium", "0xCBCBD3FF")
    blurb.wrap = true
    image(p, artwork(item, true), 960, 96, 768, 432)
    image(p, "pkg:/images/logo.png", 1464, 120, 240, 61, "scaleToFit")
    actions = ["Pantalla completa", "Idioma", "Resolución", "Favorito"]
    icons = ["corners-out", "subtitles", "arrows-down-up", "star"]
    if m.saved.DoesExist(item.contentId) then actions[3] = "En mi lista"
    if item.programType = "teleplay" and m.episodeCount > 1 then actions[0] = "Episodios · " + m.episode.ToStr()
    for i = 0 to 3
        x = 192 + 387 * i
        shade = "0x19191EFF"
        if i = 0 then shade = "0xD60836FF"
        shape(p, x, 543, 366, 69, shade)
        image(p, "pkg:/images/" + icons[i] + ".png", x + 23, 554, 45, 45, "scaleToFit")
        label(p, actions[i], x + 82, 549, 279, 52, 29, "DMSans-SemiBold")
        if m.suggestionIndex < 0 and m.actionIndex = i then frame(p, x, 543, 366, 69)
    end for
    shape(p, 192, 637, 6, 30, "0xD60836FF")
    label(p, "Quizás te guste", 219, 625, 780, 54, 36, "Sora-SemiBold")
    for i = 0 to m.suggestions.Count() - 1
        x = 192 + 213 * i
        entry = m.suggestions[i]
        image(p, artwork(entry, false), x, 684, 177, 249)
        label(p, text(entry.name), x, 936, 177, 41, 23)
        if m.suggestionIndex = i then frame(p, x, 684, 177, 249)
    end for
end sub

sub linkRoku()
    m.modal.visible = true
    m.dialogKind = "qr"
    renderLink("Generando código…", "")
    callApi("newLink", "/api/v1/roku-links", "linkCreated", {}, "", true)
end sub

sub renderLink(message, qr)
    clear(m.modal)
    shape(m.modal, 0, 0, 1920, 1080, "0x09090BD0")
    shape(m.modal, 555, 194, 810, 680, "0x19191EFF")
    shape(m.modal, 555, 194, 810, 6, "0xD60836FF")
    label(m.modal, "Vincular Roku", 610, 226, 680, 67, 45, "Sora-Bold")
    help = label(m.modal, message, 610, 308, 700, 107, 28)
    help.wrap = true
    if qr <> "" then image(m.modal, qr, 797, 431, 324, 324, "scaleToFit")
    label(m.modal, "Atrás  Cerrar", 610, 798, 680, 45, 26, "DMSans-Medium", "0xB6B6C1FF")
end sub

sub linkCreated(event)
    m.reqs.newLink = invalid
    response = event.GetData()
    if not m.modal.visible or m.dialogKind <> "qr" then return
    if response.status <> 201 or response.data = invalid
        renderLink("No pudimos generar el QR. Pulsa Atrás y vuelve a intentar.", "")
        return
    end if
    m.link = response.data
    renderLink("Escanea con la cámara del iPhone. Inicia sesión en Xstream y autoriza este Roku.", m.authOrigin + "/api/v1/roku-links/" + m.link.code + "/qr.png")
    m.pollTimer.control = "start"
end sub

sub pollLink()
    if m.link = invalid then return
    callApi("poll", "/api/v1/roku-links/" + m.link.code + "/poll", "linkPolled", { claim: m.link.claim }, "", true)
end sub

sub linkPolled(event)
    m.reqs.poll = invalid
    if not m.modal.visible or m.link = invalid then return
    response = event.GetData()
    if response.status = 410
        m.pollTimer.control = "stop"
        m.link = invalid
        renderLink("El QR venció. Pulsa Atrás y vuelve a vincular.", "")
    else if response.status = 200 and response.data <> invalid
        if response.data.state = "linked"
            m.key = response.data.token
            m.registry.Write("deviceKey", m.key)
            m.registry.Flush()
            closeModal()
            heartbeat()
            prompt("Roku vinculado. Ya puedes reproducir.")
        end if
    end if
end sub

sub closeModal()
    m.pollTimer.control = "stop"
    m.modal.visible = false
    m.link = invalid
    m.dialogKind = ""
    m.top.SetFocus(true)
end sub

sub prompt(message)
    dialog = CreateObject("roSGNode", "Dialog")
    dialog.title = "Xstream"
    dialog.message = message
    dialog.buttons = ["Aceptar"]
    dialog.ObserveField("buttonSelected", "dismissDialog")
    m.top.dialog = dialog
end sub

sub dismissDialog()
    if m.top.dialog <> invalid then m.top.dialog.close = true
    m.top.SetFocus(true)
end sub

sub showSearch()
    dialog = CreateObject("roSGNode", "KeyboardDialog")
    dialog.title = "Buscar por título, reparto o dirección"
    dialog.text = m.q
    dialog.buttons = ["Buscar", "Cancelar"]
    dialog.ObserveField("buttonSelected", "searchSelected")
    m.top.dialog = dialog
end sub

sub searchSelected(event)
    if m.top.dialog = invalid then return
    if event.GetData() = 0
        m.q = m.top.dialog.text.Trim()
        m.offset = 0
        m.section = 0
        m.zone = "cards"
        loadPage()
    end if
    dismissDialog()
end sub

sub startVideo()
    if m.key = ""
        linkRoku()
        return
    end if
    m.clock.Mark()
    callApi("play", "/api/v1/playback/" + m.item.contentId, "playLoaded", { quality: "720", episode: m.episode }, m.key, true)
    emitEvent("play_request")
end sub

sub playLoaded(event)
    m.reqs.play = invalid
    if m.screen <> "detail" then return
    response = event.GetData()
    if response.status = 401
        linkRoku()
        return
    end if
    if response.status <> 200 or response.data = invalid
        prompt("No se pudo iniciar el vídeo en 720p. Vuelve a intentar.")
        emitEvent("play_error")
        return
    end if
    path = text(response.data.hlsH264)
    if Left(path, 10) <> "/hls_h264/"
        prompt("No hay una lista H.264 disponible.")
        return
    end if
    stream = CreateObject("roSGNode", "ContentNode")
    stream.url = m.origin + path
    stream.streamFormat = "hls"
    stream.title = text(m.item.name)
    m.started = false
    m.video.content = stream
    m.video.visible = true
    m.video.SetFocus(true)
    m.video.control = "play"
end sub

sub videoChanged()
    state = m.video.state
    if state = "playing" and not m.started
        m.started = true
        emitEvent("first_frame", m.clock.TotalMilliseconds())
    else if state = "finished"
        emitEvent("play_end")
        closeVideo()
    else if state = "error"
        emitEvent("play_error")
        closeVideo()
        prompt("El televisor no pudo reproducir esta señal de 720p.")
    end if
end sub

sub closeVideo()
    m.video.visible = false
    m.video.control = "stop"
    m.top.SetFocus(true)
end sub

sub heartbeat()
    emitEvent("heartbeat")
end sub

sub emitEvent(name, ms = invalid)
    if m.key = "" then return
    event = { name: name }
    if ms <> invalid and ms <= 180000 then event.startup_ms = ms
    callApi("event-" + name, "/api/v1/events", "eventSent", event, m.key, true)
end sub

sub eventSent(event)
    source = event.GetRoSGNode()
    for each id in m.reqs
        if m.reqs[id] <> invalid and m.reqs[id].IsSameNode(source)
            m.reqs[id] = invalid
            exit for
        end if
    end for
end sub

sub detailSelect()
    if m.suggestionIndex >= 0
        showDetail(m.suggestions[m.suggestionIndex])
    else if m.actionIndex = 0
        if m.item.programType = "teleplay" and m.episodeCount > 1
            m.modal.visible = true
            m.dialogKind = "episode"
            drawEpisode()
        else
            startVideo()
        end if
    else if m.actionIndex = 1
        prompt("Usa el menú de opciones durante la reproducción para las pistas que tenga la señal.")
    else if m.actionIndex = 2
        prompt("HD · 720p")
    else
        key = m.item.contentId
        if m.saved.DoesExist(key)
            m.saved.Delete(key)
        else
            m.saved[key] = { contentId: key, name: m.item.name, posterList: m.item.posterList, score: m.item.score }
        end if
        m.registry.Write("saved", FormatJson(m.saved))
        m.registry.Flush()
        renderDetail()
    end if
end sub

sub drawEpisode()
    clear(m.modal)
    shape(m.modal, 0, 0, 1920, 1080, "0x09090BD0")
    shape(m.modal, 613, 350, 694, 340, "0x19191EFF")
    shape(m.modal, 613, 350, 694, 6, "0xD60836FF")
    label(m.modal, "Seleccionar episodio", 659, 395, 600, 70, 42, "Sora-Bold")
    label(m.modal, "‹    " + m.episode.ToStr() + " de " + m.episodeCount.ToStr() + "    ›", 659, 478, 600, 81, 41, "DMSans-Bold")
    label(m.modal, "← / → Cambiar     OK Reproducir", 659, 590, 600, 56, 25)
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false
    if m.video.visible
        if key = "back"
            closeVideo()
            emitEvent("play_end")
            return true
        end if
        return false
    end if
    if m.modal.visible
        if m.dialogKind = "episode"
            if key = "left" or key = "right"
                delta = 1
                if key = "left" then delta = -1
                m.episode = clamp(m.episode + delta, 1, m.episodeCount)
                drawEpisode()
                return true
            else if key = "OK"
                closeModal()
                renderDetail()
                startVideo()
                return true
            end if
        end if
        if key = "back"
            closeModal()
            return true
        end if
        return false
    end if
    if key = "options"
        linkRoku()
        return true
    end if
    if m.screen = "detail"
        if key = "back"
            m.screen = "catalog"
            m.detailView.visible = false
            m.catalogView.visible = true
        else if key = "down" and m.suggestions.Count() > 0
            m.suggestionIndex = 0
        else if key = "up"
            m.suggestionIndex = -1
        else if key = "left" or key = "right"
            delta = 1
            if key = "left" then delta = -1
            if m.suggestionIndex < 0
                m.actionIndex = clamp(m.actionIndex + delta, 0, 3)
            else
                m.suggestionIndex = clamp(m.suggestionIndex + delta, 0, m.suggestions.Count() - 1)
            end if
        else if key = "OK"
            detailSelect()
        else
            return false
        end if
        if m.screen = "detail" then renderDetail()
        return true
    end if
    if key = "fastforward" and m.offset + m.pageSize < m.total
        m.offset = m.offset + m.pageSize
        loadPage()
    else if key = "rewind" and m.offset > 0
        m.offset = m.offset - m.pageSize
        loadPage()
    else if m.zone = "menu"
        if key = "up"
            m.menuFocus = clamp(m.menuFocus - 1, 0, m.menu.Count() - 1)
        else if key = "down"
            m.menuFocus = clamp(m.menuFocus + 1, 0, m.menu.Count() - 1)
        else if key = "right"
            m.zone = "cards"
        else if key = "OK" and m.reqs.catalog = invalid
            m.section = m.menuFocus
            m.offset = 0
            m.q = ""
            m.zone = "cards"
            loadPage()
            if m.menu[m.section].icon = "gear" then linkRoku()
        else
            return false
        end if
    else if m.zone = "header"
        if key = "OK"
            showSearch()
        else if key = "down"
            m.zone = "cards"
        else if key = "left"
            m.zone = "menu"
        else
            return false
        end if
    else if key = "back"
        if m.section = 0 and m.q = "" and m.offset = 0 then return false
        m.section = 0 : m.offset = 0 : m.q = ""
        loadPage()
    else if key = "OK"
        if m.items.Count() > 0 and m.cardIndex < m.items.Count()
            showDetail(m.items[m.cardIndex])
        else if m.menu[m.section].icon = "gear"
            linkRoku()
        else
            loadPage()
        end if
    else if key = "left" or key = "right" or key = "up" or key = "down"
        moveCards(key)
    else
        return false
    end if
    renderCatalog()
    return true
end function

function clamp(n, low, high) as Integer
    if n < low then return low
    if n > high then return high
    return n
end function

sub moveCards(key)
    index = m.cardIndex
    start = 0 : finish = 1
    if index >= 6
        start = 6 : finish = 12
    else if index >= 2
        start = 2 : finish = 5
    end if
    if key = "left"
        if index = start
            m.zone = "menu"
            m.menuFocus = m.section
        else
            m.cardIndex = index - 1
        end if
    else if key = "right"
        if index < finish and index + 1 < m.items.Count() then m.cardIndex = index + 1
    else if key = "up"
        if index < 2
            m.zone = "header"
        else if index < 6
            m.cardIndex = Int((index - 2) / 2)
        else
            m.cardIndex = clamp(2 + Int((index - 6) * 4 / 7), 2, 5)
        end if
    else if key = "down"
        target = index
        if index < 2
            target = 2 + index * 2
        else if index < 6
            target = 6 + Int((index - 2) * 7 / 4)
        end if
        if target < m.items.Count() then m.cardIndex = target
    end if
end sub
