sub init()
    m.publicOrigin = "https://ogcorps.com"
    m.secureOrigin = "https://ogcorps.com:8443"
    m.catalog = m.top.FindNode("catalog")
    m.video = m.top.FindNode("video")
    m.notice = m.top.FindNode("notice")
    m.headline = m.top.FindNode("headline")
    m.connection = m.top.FindNode("connection")
    m.clock = CreateObject("roTimespan")
    m.items = []
    m.offset = 0
    m.total = 0
    m.kind = "movie"
    m.registry = CreateObject("roRegistrySection", "xstream")
    m.key = m.registry.Read("deviceKey")
    m.catalog.ObserveField("itemFocused", "showSelection")
    m.catalog.ObserveField("itemSelected", "selectTitle")
    m.video.ObserveField("state", "videoChanged")
    timer = m.top.FindNode("heartbeat")
    timer.ObserveField("fire", "ping")
    timer.control = "start"
    m.catalog.SetFocus(true)
    showConnection()
    loadCatalog()
    ping()
end sub

sub showConnection()
    if m.key = ""
        m.connection.text = "Dispositivo sin vincular"
    else
        m.connection.text = "Dispositivo vinculado"
    end if
end sub

sub loadCatalog()
    if m.fetch <> invalid then return
    m.notice.text = "Cargando catálogo…"
    m.fetch = CreateObject("roSGNode", "XstreamApi")
    m.fetch.url = m.publicOrigin + "/api/v1/catalog?type=" + m.kind + "&sort=recent&limit=24&offset=" + m.offset.ToStr()
    m.fetch.ObserveField("result", "catalogLoaded")
    m.fetch.control = "run"
end sub

sub catalogLoaded(event)
    response = event.GetData()
    m.fetch = invalid
    if response.status <> 200 or response.data = invalid
        m.notice.text = "No pudimos cargar el catálogo. Pulsa OK para reintentar."
        return
    end if
    page = response.data
    if page.items = invalid or page.total = invalid
        m.notice.text = "El servicio no devolvió el catálogo esperado."
        return
    end if
    m.items = page.items
    m.total = page.total
    listing = CreateObject("roSGNode", "ContentNode")
    if m.offset > 0 then appendRow(listing, "‹ Página anterior")
    for each entry in m.items
        appendRow(listing, asText(entry.name))
    end for
    if m.offset + m.items.Count() < m.total then appendRow(listing, "Página siguiente ›")
    m.catalog.content = listing
    m.catalog.jumpToItem = 0
    m.notice.text = ""
    if m.items.Count() = 0 then m.notice.text = "No hay títulos en esta sección."
    showSelection()
end sub

sub appendRow(parent, text)
    row = parent.CreateChild("ContentNode")
    row.title = text
end sub

function asText(value) as String
    if Type(value) = "String" or Type(value) = "roString" then return value
    return ""
end function

function focusedEntry(index) as Dynamic
    if m.offset > 0 then index = index - 1
    if index < 0 or index >= m.items.Count() then return invalid
    return m.items[index]
end function

sub showSelection()
    entry = focusedEntry(m.catalog.itemFocused)
    title = m.top.FindNode("title")
    summary = m.top.FindNode("summary")
    poster = m.top.FindNode("poster")
    if entry = invalid
        title.text = ""
        summary.text = ""
        poster.uri = ""
        return
    end if
    title.text = asText(entry.name)
    summary.text = asText(entry.description)
    if summary.text = "" then summary.text = asText(entry.introduction)
    poster.uri = ""
    if Type(entry.posterList) = "roArray"
        for each artwork in entry.posterList
            url = asText(artwork.fileUrl)
            if artwork.fileType = "icon" and Left(url, 8) = "https://"
                poster.uri = url
                exit for
            end if
        end for
    end if
end sub

sub selectTitle()
    if m.fetch <> invalid or m.playRequest <> invalid then return
    index = m.catalog.itemSelected
    count = m.items.Count()
    if count = 0
        loadCatalog()
        return
    end if
    if m.offset > 0 and index = 0
        m.offset = m.offset - 24
        loadCatalog()
        return
    end if
    entry = focusedEntry(index)
    if entry = invalid
        if m.offset + count < m.total
            m.offset = m.offset + 24
            loadCatalog()
        end if
        return
    end if
    if m.key = ""
        showLink()
        return
    end if
    m.playingTitle = asText(entry.name)
    m.clock.Mark()
    m.notice.text = "Preparando reproducción HD…"
    m.playRequest = CreateObject("roSGNode", "XstreamApi")
    m.playRequest.url = m.secureOrigin + "/api/v1/playback/" + asText(entry.contentId)
    m.playRequest.bearer = m.key
    m.playRequest.jsonBody = FormatJson({ quality: "720", episode: 1 })
    m.playRequest.ObserveField("result", "playbackLoaded")
    m.playRequest.control = "run"
    sendEvent("play_request")
end sub

sub playbackLoaded(event)
    response = event.GetData()
    m.playRequest = invalid
    if response.status = 401
        m.notice.text = "Revisa la clave o la suscripción del dispositivo desde el panel."
        return
    end if
    if response.status <> 200 or response.data = invalid
        m.notice.text = "No se pudo iniciar el vídeo. Reintenta en unos segundos."
        sendEvent("play_error")
        return
    end if
    path = asText(response.data.hlsH264)
    if Left(path, 10) <> "/hls_h264/"
        m.notice.text = "La API no devolvió una emisión compatible con Roku."
        sendEvent("play_error")
        return
    end if
    stream = CreateObject("roSGNode", "ContentNode")
    stream.url = m.secureOrigin + path
    stream.streamFormat = "hls"
    stream.title = m.playingTitle
    m.started = false
    m.video.content = stream
    m.video.visible = true
    m.video.SetFocus(true)
    m.video.control = "play"
    m.notice.text = ""
end sub

sub videoChanged()
    state = m.video.state
    if state = "playing" and not m.started
        m.started = true
        sendEvent("first_frame", m.clock.TotalMilliseconds())
    else if state = "finished"
        sendEvent("play_end")
        closeVideo()
    else if state = "error"
        sendEvent("play_error")
        closeVideo()
        m.notice.text = "Roku no pudo reproducir la señal HD."
    end if
end sub

sub closeVideo()
    m.video.control = "stop"
    m.video.visible = false
    m.catalog.SetFocus(true)
end sub

sub showLink()
    if m.top.dialog <> invalid then return
    dialog = CreateObject("roSGNode", "KeyboardDialog")
    dialog.title = "Vincular este Roku · clave del panel"
    dialog.buttons = ["Vincular", "Cancelar"]
    dialog.ObserveField("buttonSelected", "saveLink")
    m.top.dialog = dialog
end sub

sub saveLink(event)
    dialog = m.top.dialog
    if dialog = invalid then return
    if event.GetData() = 0
        entered = dialog.text.Trim()
        if Len(entered) < 32
            m.notice.text = "La clave está incompleta. Vuelve a copiarla desde el panel."
        else
            m.key = entered
            m.registry.Write("deviceKey", m.key)
            m.registry.Flush()
            showConnection()
            ping()
        end if
    end if
    dialog.close = true
    m.catalog.SetFocus(true)
end sub

sub ping()
    sendEvent("heartbeat")
end sub

sub sendEvent(name, duration = invalid)
    if m.key = "" or m.telemetry <> invalid then return
    event = { name: name }
    if duration <> invalid and duration <= 180000 then event.startup_ms = duration
    m.telemetry = CreateObject("roSGNode", "XstreamApi")
    m.telemetry.url = m.secureOrigin + "/api/v1/events"
    m.telemetry.bearer = m.key
    m.telemetry.jsonBody = FormatJson(event)
    m.telemetry.ObserveField("result", "telemetryDone")
    m.telemetry.control = "run"
end sub

sub telemetryDone(event)
    m.telemetry = invalid
    if event.GetData().status = 401 then m.connection.text = "Vinculación pendiente de validar"
end sub

function onKeyEvent(key, press) as Boolean
    if not press then return false
    if key = "back" and m.video.visible
        sendEvent("play_end")
        closeVideo()
        return true
    end if
    if m.video.visible then return false
    if key = "options"
        showLink()
        return true
    end if
    if (key = "right" or key = "left") and m.fetch = invalid and m.playRequest = invalid
        if m.kind = "movie"
            m.kind = "teleplay"
            m.headline.text = "Catálogo · Series"
        else
            m.kind = "movie"
            m.headline.text = "Catálogo · Películas"
        end if
        m.offset = 0
        loadCatalog()
        return true
    end if
    if key = "OK" and m.items.Count() = 0 and m.fetch = invalid
        loadCatalog()
        return true
    end if
    return false
end function
