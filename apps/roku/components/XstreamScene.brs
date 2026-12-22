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
    pulse = m.top.FindNode("pulse")
    pulse.observeField("fire","heartbeat")
    pulse.control = "start"
    m.registry = CreateObject("roRegistrySection","xstream")
    m.key = m.registry.read("deviceKey")
    m.reqs = {}
    m.stack = []
    m.state = {page:"0202"}
    m.focus = ""
    m.last = ""
    m.pin = ""
    m.videoMode = false
    m.overlay = false
    m.video.observeField("state","videoChanged")
    m.top.setFocus(true)
    image(m.page,"pkg:/images/logo.png",720,457,480,122,"scaleToFit")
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

sub loadView()
    m.pin = ""
    m.busy = true
    callApi("view","/api/v1/tv/view","loaded",m.state,m.key)
end sub

sub loaded(event)
    m.reqs.view = invalid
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
                mode = "scaleToZoom"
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
end sub

sub navigate(act)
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
        if m.saveKind="pin" or m.saveKind="unlock" or m.saveKind="clear" or m.saveKind="read"
            previous()
        else
            loadView()
        end if
    end if
end sub

sub startVideo(act)
    if m.key = ""
        linkRoku()
        return
    end if
    if m.overlay
        progress()
        restoreDetail()
        m.videoMode = false
        m.video.control = "stop"
        m.video.visible = false
        m.tick.control = "stop"
    end if
    m.playing = act
    m.busy = true
    toast("Preparando vídeo HD…")
    callApi("play","/api/v1/playback/"+act.item,"playLoaded",{episode:act.episode,quality:"720"},m.key)
end sub

sub playLoaded(event)
    m.reqs.play = invalid
    m.busy = false
    r = event.getData()
    if m.playing = invalid then return
    if r.status=401 or r.status=403
        eraseDevice()
        linkRoku()
        return
    end if
    if r.status<>200 or r.data=invalid
        toast("No se pudo iniciar el vídeo. Pulsa OK para reintentar.")
        return
    end if
    path = text(r.data.hlsH264)
    if left(path,10)<>"/hls_h264/" then return
    agent = CreateObject("roHttpAgent")
    agent.SetCertificatesFile("common:/certs/ca-bundle.crt")
    agent.addHeader("Authorization","Bearer "+m.key)
    m.video.setHttpAgent(agent)
    stream = CreateObject("roSGNode","ContentNode")
    stream.url = m.origin+path
    stream.streamFormat = "hls"
    stream.title = m.playing.name
    stream.playStart = m.playing.start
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
    drawTransport()
end sub

sub videoChanged()
    if not m.videoMode then return
    if m.video.state = "finished" or m.video.state = "error"
        failed = m.video.state = "error"
        closeVideo()
        if failed then toast("No se pudo reproducir este título. Intenta de nuevo.")
    else if m.video.state = "playing" or m.video.state = "paused"
        if m.transport.visible then drawTransport()
        if m.video.state = "playing" and not m.started
            m.started=true
            emitEvent("first_frame")
        end if
    end if
end sub

sub optionsVideo(dest = "0408")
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
    progress()
    restoreDetail()
    m.videoMode = false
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

sub emitEvent(name)
    if m.key<>"" then callApi("ping","/api/v1/events","pingSent",{name:name},m.key)
end sub

sub pingSent(event)
    m.reqs.ping = invalid
    if event.getData().status=401
        eraseDevice()
        if m.videoMode then closeVideo()
        toast("La sesión terminó. Vuelve a vincular el televisor.")
    end if
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false
    if m.modal.visible
        if key="back" then closeLink()
        if key="OK" and m.link=invalid and m.reqs.newLink=invalid then linkRoku()
        return true
    end if
    if m.videoMode and not m.overlay then return videoKey(key)
    if m.busy
        if key="back" and m.reqs.play<>invalid
            m.playing = invalid
            m.busy = false
            m.reqs.play.unobserveField("result")
            m.reqs.play = invalid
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
        navigate({op:"go",state:{page:"0801"}})
        return true
    end if
    if m.buttons=invalid then return false
    b = m.buttons[m.focus]
    if b=invalid then return false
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
    image(m.transport,"pkg:/images/gradient.png",0,370,1920,710,"scaleToFill")
    label(m.transport,m.playing.name,192,653,1536,74,54,"Sora-Bold")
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
    if not m.transport.visible then return
    updateTransport()
    if m.video.state="playing" then m.timeout=m.timeout-1
    if m.timeout<=0 then m.transport.visible=false
end sub

function videoKey(key) as Boolean
    if key="back"
        closeVideo()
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
