sub init()
    m.origin = "https://ogcorps.com"
    m.authOrigin = m.origin
    m.page = m.top.FindNode("page")
    m.video = m.top.FindNode("video")
    m.outline = m.top.FindNode("outline")
    m.transport = m.top.findNode("transport")
    m.tick = m.top.findNode("tick")
    m.tick.observeField("fire","tickPlayer")
    m.modal = m.top.FindNode("modalView")
    m.notice = m.top.FindNode("notice")
    m.hide = m.top.FindNode("hide")
    m.hide.observeField("fire","hideNotice")
    m.pollTimer = m.top.FindNode("linkTimer")
    m.pollTimer.observeField("fire","pollLink")
    m.preloadTimer = m.top.FindNode("preloadTimer")
    m.preloadTimer.observeField("fire","firePreload")
    pulse = m.top.FindNode("pulse")
    pulse.observeField("fire","heartbeat")
    pulse.control = "start"
    di = CreateObject("roDeviceInfo")
    hevcMain = di.CanDecodeVideo({Codec: "hevc", Profile: "main"})
    hevcAny = di.CanDecodeVideo({Codec: "hevc"})
    m.supportsHevc = (hevcMain <> invalid and hevcMain.result = true) or (hevcAny <> invalid and hevcAny.result = true)
    m.registry = CreateObject("roRegistrySection","xstream")
    m.key = m.registry.read("deviceKey")
    m.reqs = {}
    m.requestSerial = 0
    m.stack = []
    m.state = {page:"0202"}
    m.focus = ""
    m.last = ""
    m.pin = ""
    m.privateAccess = ""
    m.pendingPreload = invalid
    m.lastPreloadTag = ""
    m.fallbackPath = ""
    m.triedFallback = false
    m.nextEpPreloaded = false
    m.playSpan = invalid
    m.privacyTimer = m.top.findNode("privacyTimer")
    m.privacyTimer.observeField("fire","privateTimeout")
    m.browsing = false
    m.previewPending = false
    m.videoMode = false
    m.overlay = false
    m.changingSection = false
    m.enterSection = false
    m.video.observeField("state","videoChanged")
    m.top.setFocus(true)
    image(m.page,"pkg:/images/logo.png",720,457,480,122,"scaleToFit")
    initViewer()
    loadView()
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
    ' La TV reserva unos 50 MB para texturas y un arte de 1920x1080 ocupa 8 MB sin reducir.
    ' Las medidas van antes de uri. Los recursos pkg:/ ya son pequeños y no las necesitan.
    if left(uri,4) = "http"
        node.loadWidth = w
        node.loadHeight = h
    end if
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

sub frame(parent, x, y, w, h)
    shape(parent, x - 8, y - 8, w + 16, 5, "0xFAFAFCFF")
    shape(parent, x - 8, y + h + 3, w + 16, 5, "0xFAFAFCFF")
    shape(parent, x - 8, y - 3, 5, h + 6, "0xFAFAFCFF")
    shape(parent, x + w + 3, y - 3, 5, h + 6, "0xFAFAFCFF")
end sub

sub callApi(id, path, callback, data = invalid, key = "", auth = false, query = "")
    if m.reqs[id] <> invalid then return
    task = CreateObject("roSGNode", "XstreamApi")
    m.requestSerial = m.requestSerial + 1
    task.id = id + "-" + m.requestSerial.toStr()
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
    renderLink("Escanea con tu celular. Inicia sesión en Xstream y autoriza este Roku.", m.authOrigin + "/api/v1/roku-links/" + m.link.code + "/qr.png")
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
    if response.status = 410 or response.status = 403
        m.pollTimer.control = "stop"
        m.link = invalid
        renderLink("El QR venció. Pulsa Atrás y vuelve a vincular.", "")
    else if response.status = 200 and response.data <> invalid
        if response.data.state = "linked"
            m.key = response.data.token
            m.registry.Write("deviceKey", m.key)
            m.registry.Flush()
            closeLink()
            heartbeat()
            toast("Roku vinculado. Ya puedes reproducir.")
            loadView()
            openViewer("profiles")
        end if
    end if
end sub

sub closeLink()
    m.link = invalid
    m.pollTimer.control = "stop"
    m.modal.visible = false
    if m.reqs.poll<>invalid
        m.reqs.poll.unobserveField("result")
        m.reqs.poll=invalid
    end if
    m.dialogKind = ""
    clear(m.modal)
end sub

sub toast(message)
    clear(m.notice)
    shape(m.notice,310,910,1300,96,"0x25252DFF")
    txt = label(m.notice,message,329,910,1262,96,29,"DMSans-SemiBold")
    txt.horizAlign = "center"
    txt.vertAlign = "center"
    txt.wrap = true
    m.hide.control = "start"
end sub

sub hideNotice()
    clear(m.notice)
end sub

sub lockPrivate()
    if m.privateAccess = "" then return
    callApi("lock","/api/v1/tv/lock","locked",{access:m.privateAccess},m.key)
    m.privateAccess = ""
    m.privacyTimer.control = "stop"
    clear(m.page)
    clear(m.outline)
end sub

sub locked(event)
    m.reqs.lock = invalid
end sub

sub privateTimeout()
    if m.privateAccess = "" or m.videoMode then return
    if m.busy
        m.privacyTimer.control = "start"
        return
    end if
    navigate({op:"home",state:{page:"0202"}})
end sub

function trackTitle(track, isAudio, number) as String
    code = LCase(text(track.Language))
    languages = {spa:"Español",es:"Español",eng:"Inglés",en:"Inglés",por:"Portugués",pt:"Portugués",fra:"Francés",fre:"Francés",ita:"Italiano",deu:"Alemán",jpn:"Japonés",kor:"Coreano"}
    title = text(track.Description)
    if isAudio then title = text(track.Name)
    if languages[code] <> invalid
        title = languages[code]
    else if title = "" and code <> "und"
        title = code
    end if
    if title = "" then title = "Pista"
    return number.toStr() + " · " + left(title,70)
end function

sub describeTracks(body)
    m.audioIds = []
    m.subtitleIds = []
    body.audio = []
    body.subtitles = []
    for each tr in m.video.availableAudioTracks
        id = text(tr.Track)
        if id <> "" and m.audioIds.count() < 128
            m.audioIds.push(id)
            body.audio.push({name:trackTitle(tr,true,m.audioIds.count()),selected:(id=m.video.currentAudioTrack)})
        end if
    end for
    for each tr in m.video.availableSubtitleTracks
        id = text(tr.TrackName)
        if id <> "" and m.subtitleIds.count() < 128
            m.subtitleIds.push(id)
            enabled = LCase(m.video.globalCaptionMode) <> "off" and id=m.video.currentSubtitleTrack
            body.subtitles.push({name:trackTitle(tr,false,m.subtitleIds.count()),selected:enabled})
        end if
    end for
end sub

sub chooseTrack(act)
    if not m.videoMode then return
    if act.kind="audio"
        if act.index>=0 and act.index<m.audioIds.count() then m.video.audioTrack=m.audioIds[act.index]
    else
        if m.originalCaptions=invalid then m.originalCaptions=m.video.globalCaptionMode
        if act.index=-1
            m.video.globalCaptionMode="Off"
        else if act.index>=0 and act.index<m.subtitleIds.count()
            m.video.subtitleTrack=m.subtitleIds[act.index]
            m.video.globalCaptionMode="On"
        end if
    end if
    resumeVideo()
end sub

sub loadView()
    if not m.overlay then resetRows()
    m.pin = ""
    m.busy = true
    m.preloadTimer.control = "stop"
    m.pendingPreload = invalid
    body = {}
    body.append(m.state)
    body.client = 6
    body.hevc = m.supportsHevc
    isGuide = m.state.page="0201" or m.state.page="0302" or m.state.page="0303"
    if isGuide
        if isChannel() then body.tuned=m.playing.item
    else if not m.overlay and (m.browsing or m.previewPending)
        stopChannel()
    end if
    if m.state.page="1201" or m.state.page="1202"
        body.access = m.privateAccess
        m.privacyTimer.control = "stop"
        m.privacyTimer.control = "start"
    else if not m.overlay
        lockPrivate()
    end if
    if m.videoMode and (m.state.page="0409" or m.state.page="0509") then describeTracks(body)
    callApi("view","/api/v1/tv/view","loaded",body,m.key)
end sub

sub loaded(event)
    if m.reqs.view=invalid then return
    if event.getNode()<>m.reqs.view.id then return
    m.reqs.view = invalid
    m.changingSection=false
    m.busy = false
    r = event.getData()
    if r.status <> 200 or r.data = invalid
        m.retry = true
        toast("No se pudo abrir la pantalla. Pulsa OK para reintentar.")
        return
    end if
    m.retry = false
    m.view = r.data
    if not m.view.linked and m.key <> "" then eraseDevice()
    m.buttons = {}
    for each control in m.view.controls
        m.buttons[control.id] = control
    end for
    if m.buttons[m.focus] = invalid then m.focus = m.view.focus
    clear(m.page)
    m.clockLabel = invalid
    m.pinLabel = invalid
    m.fills = {}
    m.highlight = invalid
    m.scroll = m.page.createChild("Group")
    m.fixed = m.page.createChild("Group")
    m.isSeries = m.view.shift = 216
    for each n in m.view.nodes
        parent = m.fixed
        if m.view.shift > 0 and not m.isSeries and n[1] >= 438 and n[2] >= 200 then parent = m.scroll
        if m.isSeries and n[2] >= 855 then parent = m.scroll
        x = n[1]
        y = n[2]
        w = n[3]
        h = n[4]
        if n[0] = "box"
            node = shape(parent,x,y,w,h,colorString(n[5]))
            if n[5] = "25252D" or n[5] = "370E1B" then m.fills[x.toStr()+"_"+y.toStr()] = {node:node, base:colorString(n[5])}
        else if n[0] = "image"
            uri = n[5]
            mode = "scaleToFit"
            if left(uri,8) = "https://"
                if h>80 then mode = "scaleToZoom"
            else if left(uri,1) = "/"
                uri = m.origin + uri
            else
                if uri = "gradient" then mode = "scaleToFill"
                uri = "pkg:/images/" + uri + ".png"
            end if
            pic = image(parent,uri,x,y,w,h,mode)
        else if n[0] = "label"
            txt = label(parent,n[5],x,y,w,h,n[6],n[8],colorString(n[7]))
            txt.vertAlign = "center"
            txt.horizAlign = n[9]
            if h >= n[6]*2.5
                txt.wrap = true
                txt.numLines = int(h/(n[6]*1.15))
            end if
            if n[5] = "@clock" then m.clockLabel = txt
            if n[5] = "@pin" then m.pinLabel = txt
        end if
    end for
    if m.view.shift = 210 then m.scroll.clippingRect = [423,191,1410,889]
    refreshLabels()
    drawFocus()
    if m.enterSection
        m.enterSection=false
        enterContent()
    end if
    if m.view.liveGuide=true
        initRows()
        if not m.view.linked and isChannel() then stopChannel()
        if isChannel()
            showGuide()
        else if not m.previewPending and m.view.preview<>invalid
            startVideo(m.view.preview,true)
        end if
    end if
end sub

function colorString(value) as String
    if len(value) = 6 then return "0x"+value+"FF"
    return "0x"+value
end function

sub refreshLabels()
    if m.clockLabel <> invalid
        clock = CreateObject("roDateTime")
        clock.toLocalTime()
        m.clockLabel.text = right("0"+clock.getHours().toStr(),2)+":"+right("0"+clock.getMinutes().toStr(),2)
    end if
    if m.pinLabel <> invalid then m.pinLabel.text = left("●●●●",len(m.pin))+mid("––––",len(m.pin)+1)
end sub

sub drawFocus()
    clear(m.outline)
    if m.highlight <> invalid then m.highlight.node.color = m.highlight.base
    b = m.buttons[m.focus]
    if b = invalid then return
    a = b.box
    offset = 0
    if left(m.focus,4)="post" or m.focus="all" or left(m.focus,3)="rec" then offset = m.view.shift
    m.scroll.translation = [0,-offset]
    if m.view.shift = 210 then m.scroll.clippingRect = [423,191+offset,1410,889]
    if m.isSeries
        if offset > 0
            m.fixed.clippingRect = [0,0,1920,623]
        else
            m.fixed.clippingRect = [0,0,1920,1080]
        end if
    end if
    m.highlight = m.fills[a[0].toStr()+"_"+a[1].toStr()]
    if m.highlight <> invalid and left(m.focus,3)<>"nav" then m.highlight.node.color = "0xD60836FF"
    frame(m.outline,a[0],a[1]-offset,a[2],a[3])
    if left(m.focus,3)<>"nav" and left(m.focus,4)<>"tool" then m.last = m.focus
    schedulePreload(b)
end sub

sub schedulePreload(b)
    m.preloadTimer.control = "stop"
    if m.key = "" or b = invalid or b.action = invalid then return
    act = b.action
    kind = "vod"
    item = ""
    ep = 1
    if act.op = "play"
        item = text(act.item)
        if text(act.stream) <> "" then kind = text(act.stream)
        if act.episode <> invalid then ep = int(act.episode)
    else if act.op = "go" and act.state <> invalid
        pg = text(act.state.page)
        if pg <> "0401" and pg <> "0502" then return
        item = text(act.state.item)
        if act.state.episode <> invalid then ep = int(act.state.episode)
    else
        return
    end if
    if item = "" then return
    m.pendingPreload = {kind: kind, item: item, episode: ep, access: m.privateAccess, hevc: m.supportsHevc}
    m.preloadTimer.control = "start"
end sub

sub firePreload()
    if m.key = "" or m.pendingPreload = invalid then return
    tag = m.pendingPreload.kind + ":" + m.pendingPreload.item + ":" + m.pendingPreload.episode.toStr()
    if tag = m.lastPreloadTag then return
    m.lastPreloadTag = tag
    if m.reqs.preload <> invalid
        m.reqs.preload.unobserveField("result")
        m.reqs.preload = invalid
    end if
    callApi("preload", "/api/v1/tv/preload", "preloadSent", m.pendingPreload, m.key)
end sub

sub preloadSent(event)
    m.reqs.preload = invalid
end sub

sub navigate(act)
    m.enterSection=false
    m.changingSection=false
    if act.op = "home"
        m.stack = []
    else if act.op = "go"
        if m.stack.count() >= 24 then m.stack.shift()
        m.stack.push({state:m.state,focus:m.focus})
    end if
    m.state = act.state
    m.focus = ""
    m.last = ""
    loadView()
end sub

function previous() as Boolean
    if m.guideCache<>invalid then m.guideCache.pending=-1
    if m.state.page="0201" and left(m.focus,3)<>"nav" and not m.overlay
        if m.buttons.nav1<>invalid
            m.focus="nav1"
            drawFocus()
            return true
        end if
    end if
    if m.overlay and m.stack.count() = m.videoDepth
        resumeVideo()
        return true
    end if
    if m.stack.count() > 0
        prev = m.stack.pop()
        m.state = prev.state
        m.focus = prev.focus
        m.last = ""
        loadView()
        return true
    end if
    if m.state.page <> "0202"
        navigate({op:"home",state:{page:"0202"}})
        return true
    end if
    if m.focus <> "nav0" and m.buttons <> invalid
        m.focus = "nav0"
        drawFocus()
        return true
    end if
    return false
end function

sub execute(act)
    op = act.op
    if op = "back"
        previous()
    else if op = "link"
        linkRoku()
    else if op = "track"
        chooseTrack(act)
    else if op = "resume"
        resumeVideo()
    else if op = "play"
        startVideo(act)
    else if op = "logout"
        callApi("save","/api/v1/devices/logout","saved",{},m.key)
        m.busy = true
        m.saveKind = "logout"
    else if op = "edit"
        q = text(m.state.q)
        if act.value = "clear"
            q = ""
        else if act.value = "erase"
            if len(q)>0 then q = left(q,len(q)-1)
        else if len(q)<36
            q = q+act.value
        end if
        m.state.q = q
        m.state.offset = 0
        loadView()
    else if op = "cache"
        clear(m.page)
        navigate({op:"replace",state:{page:"0818"}})
    else if op = "pin"
        if act.value = "Listo"
            saveChange(act.kind,m.pin)
            m.pin = ""
        else if act.value = "Borrar"
            if len(m.pin)>0 then m.pin = left(m.pin,len(m.pin)-1)
        else if len(m.pin)<4
            m.pin = m.pin+act.value
        end if
        refreshLabels()
    else if op = "change"
        saveChange(act.kind,act.value)
    else if act.state <> invalid
        if left(m.focus,3)="nav" and act.state.page = m.state.page and m.last <> "" and m.buttons[m.last] <> invalid
            m.focus = m.last
            drawFocus()
        else
            navigate(act)
        end if
    end if
end sub

sub saveChange(kind,value)
    m.saveKind = kind
    m.busy = true
    callApi("save","/api/v1/tv/change","saved",{kind:kind,value:value,item:text(m.state.item)},m.key)
end sub

sub eraseDevice()
    lockPrivate()
    m.registry.delete("deviceKey")
    m.registry.flush()
    m.key = ""
end sub

sub saved(event)
    m.reqs.save = invalid
    m.busy = false
    r = event.getData()
    if m.saveKind="logout" and (r.status=200 or r.status=401)
        eraseDevice()
        navigate({op:"home",state:{page:"0202"}})
    else if r.status=401
        linkRoku()
    else if r.status<>200
        msg = "No se guardó el cambio."
        if r.data <> invalid then msg = text(r.data.detail)
        toast(msg)
    else
        toast(text(r.data.message))
        if m.saveKind="unlock" and text(r.data.access)<>""
            m.privateAccess = r.data.access
            navigate({op:"replace",state:{page:"1201"}})
        else if m.saveKind="pin" or m.saveKind="unlock" or m.saveKind="clear" or m.saveKind="read"
            previous()
        else
            loadView()
        end if
    end if
end sub

function isChannel() as Boolean
    if m.playing=invalid or not m.videoMode then return false
    return m.playing.guide=true
end function

sub stopChannel()
    if m.reqs.play<>invalid
        m.reqs.play.unobserveField("result")
        m.reqs.play=invalid
    end if
    m.previewPending=false
    m.browsing=false
    m.videoMode=false
    m.video.control="stop"
    m.video.visible=false
    m.video.translation=[0,0]
    m.video.width=1920
    m.video.height=1080
    m.transport.visible=false
    m.tick.control="stop"
    m.playing=invalid
end sub

sub showGuide()
    m.browsing=true
    m.transport.visible=false
    m.page.visible=true
    m.outline.visible=true
    m.top.setFocus(true)
    a=m.view.window
    if a=invalid then return
    m.video.translation=[a[0],a[1]]
    m.video.width=a[2]
    m.video.height=a[3]
end sub

sub fullChannel()
    m.browsing=false
    m.video.translation=[0,0]
    m.video.width=1920
    m.video.height=1080
    m.page.visible=false
    m.outline.visible=false
    drawTransport()
end sub

sub startVideo(act,preview=false)
    if m.key = ""
        linkRoku()
        return
    end if
    if isChannel()
        if m.playing.item=act.item
            fullChannel()
            return
        end if
    end if
    if m.browsing or m.previewPending or isChannel() then stopChannel()
    if m.overlay
        progress()
        restoreDetail()
        m.videoMode = false
        m.video.control = "stop"
        m.video.visible = false
        m.tick.control = "stop"
    end if
    m.playing = act
    m.startupMs=-1
    m.activeCodec=""
    m.previewPending=preview
    m.nextEpPreloaded = false
    m.fallbackPath = ""
    m.triedFallback = false
    if not preview then m.busy = true
    m.isLive = text(act.stream)="live"
    m.playSpan = CreateObject("roTimespan")
    m.playSpan.Mark()
    emitEvent("play_request")
    if m.isLive
        toast("Conectando con el canal…")
    else
        toast("Preparando vídeo HD…")
    end if
    if text(act.stream)<>""
        callApi("play","/api/v1/tv/playback/"+act.stream+"/"+act.item,"playLoaded",{access:m.privateAccess,hevc:m.supportsHevc},m.key)
    else
        callApi("play","/api/v1/playback/"+act.item,"playLoaded",{episode:act.episode,quality:"720",hevc:m.supportsHevc},m.key)
    end if
end sub

sub playLoaded(event)
    if m.reqs.play=invalid then return
    if event.getNode()<>m.reqs.play.id then return
    m.reqs.play = invalid
    preview=m.previewPending
    m.previewPending=false
    if not preview then m.busy = false
    r = event.getData()
    if m.playing = invalid then return
    if r.data<>invalid
        if r.data.code="concurrency_limit" or r.data.code="screen_limit"
            m.page.visible=true
            m.outline.visible=true
            if m.guideCache<>invalid then paintRows()
            openViewer("limit")
            return
        end if
    end if
    if r.status=403 and text(m.playing.stream)<>""
        navigate({op:"home",state:{page:"0202"}})
        toast("Vuelve a verificar el PIN")
        return
    end if
    if r.status=401 or r.status=403
        eraseDevice()
        linkRoku()
        return
    end if
    if r.status<>200 or r.data=invalid
        m.page.visible=true
        m.outline.visible=true
        if m.guideCache<>invalid then paintRows()
        toast("No se pudo iniciar el vídeo. Pulsa OK para reintentar.")
        return
    end if
    hevcPath = text(r.data.hls)
    h264Path = text(r.data.hlsH264)
    path = h264Path
    m.activeCodec="H.264"
    m.fallbackPath = ""
    m.triedFallback = false
    if m.supportsHevc and text(r.data.codec) = "hevc" and left(hevcPath,14) = "/api/v1/media/"
        path = hevcPath
        m.activeCodec="HEVC"
        if left(h264Path,10) = "/hls_h264/" then m.fallbackPath = h264Path
    end if
    if path = "" or (left(path,10)<>"/hls_h264/" and left(path,14)<>"/api/v1/media/") then return
    agent = CreateObject("roHttpAgent")
    agent.SetCertificatesFile("common:/certs/ca-bundle.crt")
    agent.addHeader("Authorization","Bearer "+m.key)
    m.video.setHttpAgent(agent)
    stream = CreateObject("roSGNode","ContentNode")
    stream.url = m.origin+path
    stream.streamFormat = "hls"
    stream.title = m.playing.name
    if m.isLive
        stream.live = true
    else
        stream.playStart = m.playing.start
    end if
    m.video.content = stream
    m.video.visible = true
    m.videoMode = true
    m.started = false
    m.page.visible = false
    m.outline.visible = false
    hideNotice()
    m.top.setFocus(true)
    m.video.control = "play"
    m.pick = 1
    m.tick.control = "start"
    if preview
        showGuide()
    else if isChannel()
        fullChannel()
    else
        drawTransport()
    end if
end sub

sub videoChanged()
    if not m.videoMode then return
    if m.video.state = "finished" or m.video.state = "error"
        failed = m.video.state = "error"
        if failed and m.fallbackPath <> "" and not m.triedFallback
            m.triedFallback = true
            m.activeCodec="H.264"
            m.started = false
            stream = m.video.content
            if stream <> invalid
                stream.url = m.origin + m.fallbackPath
                m.video.control = "stop"
                m.video.content = stream
                m.video.control = "play"
                return
            end if
        end if
        if failed
            emitEvent("play_error")
        else if m.started
            emitEvent("play_end")
        end if
        if isChannel()
            stopChannel()
            m.page.visible=true
            m.outline.visible=true
            toast("Señal interrumpida. Elige otro canal o pulsa OK para reintentar.")
            return
        end if
        closeVideo()
        if failed then toast("No se pudo reproducir este título. Intenta de nuevo.")
    else if m.video.state = "playing" or m.video.state = "paused"
        if m.transport.visible then drawTransport()
        if m.video.state = "playing" and not m.started
            m.started=true
            ms = -1
            if m.playSpan <> invalid then ms = m.playSpan.TotalMilliseconds()
            m.startupMs=ms
            preferredTrack()
            emitEvent("first_frame", ms)
        end if
    end if
end sub

sub optionsVideo(dest = "0408")
    if text(m.playing.stream)<>"" then dest="0409"
    m.transport.visible = false
    m.video.control = "pause"
    m.video.setFocus(false)
    m.top.setFocus(true)
    m.overlay = true
    m.videoDepth = m.stack.count()
    m.beforeVideo = {state:m.state,focus:m.focus}
    m.page.visible = true
    m.outline.visible = true
    m.state = {page:dest,item:m.playing.item,episode:m.playing.episode,offset:int((m.playing.episode-1)/9)*9}
    m.focus = ""
    loadView()
end sub

sub restoreDetail()
    if not m.overlay then return
    m.overlay = false
    while m.stack.count()>m.videoDepth
        m.stack.pop()
    end while
    m.state = m.beforeVideo.state
    m.focus = m.beforeVideo.focus
end sub

sub resumeVideo()
    restoreDetail()
    m.page.visible = false
    m.outline.visible = false
    m.top.setFocus(true)
    m.video.control = "resume"
    drawTransport()
end sub

sub closeVideo()
    m.transport.visible = false
    m.tick.control = "stop"
    if m.started then emitEvent("play_end")
    m.started = false
    progress()
    restoreDetail()
    m.videoMode = false
    if m.originalCaptions<>invalid
        m.video.globalCaptionMode=m.originalCaptions
        m.originalCaptions=invalid
    end if
    m.video.control = "stop"
    m.video.visible = false
    m.video.setFocus(false)
    m.top.setFocus(true)
    m.page.visible = true
    m.outline.visible = true
    if m.state.page="0901" and m.stack.count()>0
        previous()
    else
        loadView()
    end if
end sub

sub progress()
    if m.playing = invalid or m.video.position < 1 then return
    if text(m.playing.stream)<>"" then return
    body = {kind:"progress",item:m.playing.item,episode:m.playing.episode,position:int(m.video.position),duration:int(m.video.duration)}
    callApi("progress","/api/v1/tv/change","progressSent",body,m.key)
end sub

sub progressSent(event)
    m.reqs.progress = invalid
end sub

sub heartbeat()
    refreshLabels()
    if m.videoMode then progress()
    emitEvent("heartbeat")
end sub

sub emitEvent(name, startupMs = -1)
    if m.key = "" then return
    payload = {name: name}
    if startupMs >= 0 then payload.startup_ms = int(startupMs)
    callApi("ping_" + name,"/api/v1/events","pingSent",payload,m.key)
end sub

sub pingSent(event)
    ' callApi añade "-serie" al id del nodo. La petición se guarda con el nombre sin ella.
    nodeId = event.GetNode()
    m.reqs.Delete(left(nodeId, instr(1, nodeId, "-") - 1))
    if event.getData().status=401
        eraseDevice()
        if m.videoMode then closeVideo()
        toast("La sesión terminó. Vuelve a vincular el televisor.")
    end if
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false
    if m.viewer.visible
        viewerKey(key)
        return true
    end if
    if m.modal.visible
        if key="back" then closeLink()
        if key="OK" and m.link=invalid and m.reqs.newLink=invalid then linkRoku()
        return true
    end if
    if m.videoMode and not m.overlay and not m.browsing then return videoKey(key)
    if m.busy
        if m.changingSection and left(m.focus,3)="nav"
            if key="up" or key="down"
                dest=m.buttons[m.focus].edges[key]
                if not followRail(dest) and m.buttons[dest]<>invalid
                    m.focus=dest
                    drawFocus()
                end if
            else if key="right" or key="OK"
                m.enterSection=true
            else if key="back"
                m.enterSection=false
                m.reqs.view.unobserveField("result")
                m.reqs.view=invalid
                navigate({op:"home",state:{page:"0202"}})
            end if
            return true
        end if
        if key="back" and m.reqs.play<>invalid
            m.playing = invalid
            m.busy = false
            m.reqs.play.unobserveField("result")
            m.reqs.play = invalid
            m.page.visible=true
            m.outline.visible=true
            if m.guideCache<>invalid then paintRows()
            hideNotice()
        end if
        return true
    end if
    if m.retry and key="OK"
        loadView()
        return true
    end if
    if key="back" then return previous()
    if key="options"
        if m.buttons<>invalid and m.buttons[m.focus]<>invalid and m.buttons[m.focus].favorite<>invalid
            execute(m.buttons[m.focus].favorite)
            return true
        end if
        if m.overlay
            resumeVideo()
            return true
        else if m.privateAccess<>""
            navigate({op:"home",state:{page:"0202"}})
            return true
        end if
        openViewer("menu")
        return true
    end if
    if m.buttons=invalid then return false
    b = m.buttons[m.focus]
    if b=invalid then return false
    if key="OK" and m.focus="tool3"
        openViewer("menu")
        return true
    end if
    if left(m.focus,3)="nav" and (key="OK" or key="right")
        if b.action.state<>invalid
            if b.action.state.page=m.state.page
                enterContent()
                return true
            end if
        end if
    end if
    if m.guideCache<>invalid and left(m.focus,7)="channel" and key="right"
        openViewer("issue")
        return true
    end if
    if m.guideCache<>invalid and left(m.focus,7)="channel" and (key="up" or key="down")
        delta=1
        if key="up" then delta=-1
        moveRow(delta,false)
        return true
    end if
    if key="OK"
        execute(b.action)
    else if key="play"
        if b.action.state<>invalid
            src = b.action.state
            if src.page="0401" or src.page="0502" then startVideo({item:src.item,episode:1,start:0,name:"Xstream"})
        else if b.action.op="play"
            execute(b.action)
        end if
    else
        target = b.edges[key]
        if target=invalid then return false
        if left(m.focus,3)="nav" and (key="up" or key="down")
            if followRail(target) then return true
        end if
        if target="@ok"
            execute(b.action)
        else
            if target="@last"
                target = m.last
                if m.buttons[target]=invalid then target=m.view.focus
            end if
            if m.buttons[target]<>invalid then m.focus=target
            drawFocus()
        end if
    end if
    return true
end function

function elapsed(seconds) as String
    h = int(seconds/3600)
    mins = int(seconds/60) mod 60
    s = int(seconds) mod 60
    return right("0"+h.toStr(),2)+":"+right("0"+mins.toStr(),2)+":"+right("0"+s.toStr(),2)
end function

sub drawTransport()
    clear(m.transport)
    m.transport.visible = true
    m.timeout = 6
    if isChannel()
        shape(m.transport,0,824,1920,256,"0x09090BED")
        shape(m.transport,118,861,146,48,"0xD60836FF")
        label(m.transport,"EN VIVO",137,870,135,39,24,"DMSans-Bold")
        label(m.transport,m.playing.number.toStr()+"   "+m.playing.name,300,857,1370,74,40,"Sora-Bold")
        dt=CreateObject("roDateTime")
        dt.toLocalTime()
        stamp=right("0"+dt.getHours().toStr(),2)+":"+right("0"+dt.getMinutes().toStr(),2)
        label(m.transport,stamp,1650,867,188,56,32,"DMSans-Bold")
        image(m.transport,"pkg:/images/television-simple.png",118,949,42,42,"scaleToFit")
        label(m.transport,"↑ ↓   Cambiar canal       OK   Guía       *   Opciones y ayuda       Atrás   Volver",182,950,1510,62,28,"DMSans-Medium")
        return
    end if
    image(m.transport,"pkg:/images/gradient.png",0,370,1920,710,"scaleToFill")
    label(m.transport,m.playing.name,192,653,1536,74,54,"Sora-Bold")
    if m.isLive
        shape(m.transport,192,763,168,57,"0xD60836FF")
        label(m.transport,"EN VIVO",214,773,147,45,27,"DMSans-Bold")
        label(m.transport,"OK   Audio y subtítulos      Atrás   Volver a la guía",192,867,1500,60,32,"DMSans-SemiBold")
        return
    end if
    m.nowLabel = label(m.transport,"",192,760,164,48,30,"DMSans-SemiBold")
    m.endLabel = label(m.transport,"",1581,760,171,48,30,"DMSans-SemiBold")
    shape(m.transport,369,779,1182,9,"0xFFFFFF65")
    m.fillBar = shape(m.transport,369,779,1,9,"0xFF365DFF")
    m.cursor = shape(m.transport,369,771,18,24,"0xFAFAFCFF")
    if m.pick = -1 then frame(m.transport,369,754,1182,60)
    playIcon = "pause"
    if m.video.state="paused" then playIcon="play"
    icons = ["rewind",playIcon,"fast-forward","subtitles","gear","question"]
    names = ["","","","Idioma","Opciones",""]
    xs = [192,300,408,951,1221,1539]
    sizes = [87,87,87,246,294,87]
    for i=0 to 5
        shade="0x19191EFF"
        if i=m.pick then shade="0xD60836FF"
        shape(m.transport,xs[i],847,sizes[i],87,shade)
        image(m.transport,"pkg:/images/"+icons[i]+".png",xs[i]+21,868,45,45,"scaleToFit")
        if names[i]<>"" then label(m.transport,names[i],xs[i]+81,872,sizes[i]-87,48,30,"DMSans-SemiBold")
        if i=m.pick then frame(m.transport,xs[i],847,sizes[i],87)
    end for
    updateTransport()
end sub

sub updateTransport()
    if m.isLive then return
    duration = m.video.duration
    currentPosition = m.video.position
    if duration < 0 then duration = 0
    if currentPosition < 0 then currentPosition = 0
    m.nowLabel.text = elapsed(currentPosition)
    m.endLabel.text = elapsed(duration)
    if duration > 0
        amount = int(1182*currentPosition/duration)
        m.fillBar.width = amount
        m.cursor.translation = [360+amount,771]
    end if
end sub

sub tickPlayer()
    if not m.isLive and not m.nextEpPreloaded and m.playing <> invalid and m.key <> "" and text(m.playing.stream) = ""
        dur = m.video.duration
        curPos = m.video.position
        if dur > 30 and (dur - curPos) <= 90 and m.reqs.preload = invalid
            m.nextEpPreloaded = true
            nextEp = 2
            if m.playing.episode <> invalid then nextEp = int(m.playing.episode) + 1
            callApi("preload", "/api/v1/tv/preload", "preloadSent", {kind: "vod", item: text(m.playing.item), episode: nextEp, hevc: m.supportsHevc}, m.key)
        end if
    end if
    if not m.transport.visible then return
    updateTransport()
    if m.video.state="playing" then m.timeout=m.timeout-1
    if m.timeout<=0 then m.transport.visible=false
end sub

function videoKey(key) as Boolean
    if key="options"
        openViewer("player")
        return true
    end if
    if isChannel()
        if key="back"
            if m.guideCache<>invalid then m.guideCache.pending=-1
            showGuide()
            m.state.origin="0201"
            m.focus=""
            loadView()
        else if key="up" or key="down" or key="channelup" or key="channeldown"
            delta=1
            if key="down" or key="channeldown" then delta=-1
            moveRow(delta,true)
        else if key="OK" or key="left"
            m.browsing=true
            m.transport.visible=false
            if m.state.page="0201"
                navigate({op:"go",state:{page:"0302",origin:"0201"}})
            else
                showGuide()
                if m.view.liveGuide=true and m.guideCache<>invalid
                    paintRows()
                else
                    loadView()
                end if
            end if
        else
            drawTransport()
        end if
        return true
    end if
    if key="back"
        closeVideo()
        return true
    end if
    if m.isLive
        if key="options" or (key="OK" and m.transport.visible)
            optionsVideo("0409")
        else if key="down"
            m.transport.visible=false
        else
            drawTransport()
        end if
        return true
    end if
    if key="options"
        optionsVideo()
        return true
    end if
    if not m.transport.visible and key<>"play" and key<>"fastforward" and key<>"rewind"
        m.pick=1
        drawTransport()
        return true
    end if
    if key="play" or (key="OK" and m.pick=1)
        if m.video.state="paused"
            m.video.control="resume"
        else
            m.video.control="pause"
        end if
    else if key="fastforward" or (m.pick=-1 and key="right") or (key="OK" and m.pick=2)
        if m.video.position+10 < m.video.duration then m.video.seek=m.video.position+10
    else if key="rewind" or (m.pick=-1 and key="left") or (key="OK" and m.pick=0)
        currentPosition=m.video.position-10
        if currentPosition<0 then currentPosition=0
        m.video.seek=currentPosition
    else if key="up"
        m.pick=-1
    else if key="down"
        if m.pick=-1
            m.pick=1
        else
            m.transport.visible=false
            return true
        end if
    else if key="right" and m.pick<5
        m.pick=m.pick+1
    else if key="left" and m.pick>0
        m.pick=m.pick-1
    else if key="OK" and m.pick>=3
        targets=["0409","0408","0403"]
        optionsVideo(targets[m.pick-3])
        return true
    end if
    drawTransport()
    return true
end function
