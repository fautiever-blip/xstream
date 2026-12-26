sub initViewer()
    m.viewer=m.top.findNode("viewer")
    m.viewerTrail=[]
    m.viewerPage=""
    m.viewerIndex=0
    m.viewerNames=[{name:"Mi perfil",genres:{},lang:"",ready:false}]
    m.viewerActive=0
    m.startupMs=-1
    m.activeCodec=""
    m.genres=["Acción","Comedia","Drama","Anime","Familia","Documentales"]
    m.issues=["No carga","Audio/Subtítulos desfasados","Mala calidad","Episodio incorrecto","Otro problema"]
    raw=m.registry.read("viewerProfiles")
    if raw<>""
        savedList=ParseJson(raw)
        if savedList<>invalid
            if savedList.list<>invalid and savedList.active<>invalid
                if savedList.list.count()>0 and savedList.active>=0 and savedList.active<savedList.list.count()
                    m.viewerNames=savedList.list
                    m.viewerActive=savedList.active
                end if
            end if
        end if
    end if
    openViewer("profiles")
end sub

sub saveViewer()
    m.registry.write("viewerProfiles",FormatJson({list:m.viewerNames,active:m.viewerActive}))
    m.registry.flush()
end sub

sub preferredTrack()
    lang=m.viewerNames[m.viewerActive].lang
    if lang="" then return
    for each tr in m.video.availableAudioTracks
        code=lcase(text(tr.Language))
        if code=lang or (lang="es" and code="spa") or (lang="en" and code="eng")
            m.video.audioTrack=tr.Track
            return
        end if
    end for
end sub

sub openViewer(dest)
    if m.viewer.visible then m.viewerTrail.push(m.viewerPage)
    m.viewerPage=dest
    m.viewerIndex=0
    m.viewer.visible=true
    if dest="diagnostic" then runDiagnostic()
    drawViewer()
end sub

sub closeViewer()
    m.viewer.visible=false
    m.viewerTrail=[]
    m.viewerPage=""
    clear(m.viewer)
end sub

sub backViewer()
    if m.viewerTrail.count()=0
        closeViewer()
    else
        m.viewerPage=m.viewerTrail.pop()
        m.viewerIndex=0
        drawViewer()
    end if
end sub

sub viewerText(value,x,y,w,h,size,heading)
    font="DMSans-Medium"
    color="0xB6B6C1FF"
    if heading
        font="Sora-SemiBold"
        color="0xFAFAFCFF"
    end if
    node=label(m.viewer,value,x,y,w,h,size,font,color)
    node.vertAlign="center"
    if h>110
        node.wrap=true
        node.numLines=int(h/(1.2*size))
    end if
end sub

sub sendReport(reason)
    if m.key=""
        toast("Vincula este Roku para enviar reportes.")
        return
    end if
    item=m.state
    if m.playing<>invalid then item=m.playing
    if left(m.focus,7)="channel" and (m.browsing or not isChannel()) then item=m.buttons[m.focus].action
    report={kind:"feedback",value:reason,item:text(item.item),app:CreateObject("roAppInfo").getVersion()}
    if text(item.stream)<>"live" and item.episode<>invalid then report.episode=item.episode
    if m.playing<>invalid
        if m.playing.item=item.item
            if m.activeCodec<>"" then report.codec=m.activeCodec
            if m.startupMs>=0 then report.startup_ms=int(m.startupMs)
        end if
    end if
    callApi("report","/api/v1/tv/change","reportSent",report,m.key)
end sub

sub reportSent(event)
    m.reqs.report=invalid
    r=event.getData()
    message="No se pudo enviar. Inténtalo de nuevo."
    if r.data<>invalid
        if r.status=200 then message=text(r.data.message)
        if r.status=429 then message=text(r.data.detail)
    end if
    if r.status=200 and (m.viewerPage="issue" or m.viewerPage="diagnostic")
        m.viewerReport=message
        openViewer("sent")
    else
        toast(message)
    end if
end sub

sub drawViewer()
    root=m.viewer
    clear(root)
    shape(root,0,0,1920,1080,"0x09090BFF")
    image(root,"pkg:/images/logo.png",110,84,260,66,"scaleToFit")
    title=""
    description=""
    ic="user-circle"
    lines=[]
    dest=m.viewerPage
    active=m.viewerNames[m.viewerActive]
    if dest="profiles" or dest="manage"
        title="¿Quién está viendo?"
        if dest="manage" then title="Administrar perfiles"
        description="Perfiles locales de este Roku. Selecciona con las flechas y pulsa OK."
        for i=0 to m.viewerNames.count()-1
            prefix=""
            if i=m.viewerActive then prefix="●   "
            lines.push(prefix+m.viewerNames[i].name)
        end for
        if m.viewerNames.count()<5 then lines.push("+   Añadir perfil")
        if dest="profiles"
            lines.push("Administrar perfiles")
        else
            lines.push("Listo")
        end if
    else if dest="edit"
        title=m.viewerNames[m.editIndex].name
        description="Los cambios solo se guardan en este Roku."
        lines=["Cambiar nombre"]
        if m.viewerNames.count()>1 then lines.push("Eliminar perfil")
    else if dest="delete"
        title="¿Eliminar perfil?"
        description=m.viewerNames[m.editIndex].name
        lines=["Cancelar","Eliminar de este televisor"]
    else if dest="menu"
        title=active.name
        description="Tu espacio en Xstream · Roku"
        lines=["Mi cuenta","Cambiar perfil","Preferencias de bienvenida","Comprobar conexión","Actualización y mantenimiento","Límite de pantallas · Vista previa","Recuperar contraseña"]
        if text(m.state.item)<>"" or isChannel() then lines.push("Reportar problema")
    else if dest="welcome"
        title="¿Qué te gusta ver?"
        description="Paso 1 de 3 · Selecciona tus géneros favoritos."
        ic="film-slate"
        for each genre in m.genres
            prefix=""
            if active.genres[genre]=true then prefix="✓   "
            lines.push(prefix+genre)
        end for
        lines.push("Continuar")
    else if dest="language"
        title="Idioma preferido"
        description="Paso 2 de 3 · Elige una pista de audio para tu perfil."
        ic="monitor-play"
        lines=["Español","Inglés","Original"]
    else if dest="pair"
        title="Vincula tu TV"
        description="Paso 3 de 3 · Escanea el código desde Xstream en tu celular."
        ic="devices"
        lines=["Mostrar código QR","Más tarde"]
        if m.key<>"" then lines=["TV vinculada · Ir a Inicio"]
    else if dest="diagnostic"
        title="Comprobar conexión"
        ic="devices"
        codec="H.264"
        if m.supportsHevc then codec="HEVC"
        description="Servidor de recursos · "+m.latency+chr(10)+"Códec compatible · "+codec+chr(10)+"Roku · "+CreateObject("roAppInfo").getVersion()
        lines=["Repetir prueba","Enviar diagnóstico a soporte"]
    else if dest="status"
        title="Estado de la app"
        description="Roku · "+CreateObject("roAppInfo").getVersion()+" · Vistas previas"
        ic="gear"
        lines=["Actualización recomendada","Actualización obligatoria","Mantenimiento"]
    else if dest="recommended" or dest="required"
        title="Nueva versión disponible"
        if dest="required" then title="Actualiza para continuar"
        description="Vista previa · Revisa las actualizaciones de tu Roku o descarga el paquete de desarrollo en ogcorps.com/roku.zip."
        ic="gear"
        lines=["Ver instrucciones"]
        if dest="recommended" then lines.push("Más tarde")
    else if dest="maintenance"
        title="Volvemos pronto"
        description="Vista previa · Mantenimiento en curso. Inténtalo de nuevo en unos minutos."
        ic="gear"
        lines=["Reintentar"]
    else if dest="limit"
        title="Límite de pantallas alcanzado"
        description="Vista previa · Elige qué reproducción desconectar para ver aquí."
        ic="devices"
        lines=["Desconectar Android TV · Sala","Desconectar PWA · Portátil","Mejorar plan"]
    else if dest="recover"
        title="Recuperar contraseña"
        description="Prueba de acceso con usuario@example.com. Para usar el celular, abre ogcorps.com/#/recuperar."
        ic="shield-check"
        lines=["Simular envío del código","Volver"]
    else if dest="otp"
        title="Verifica tu correo"
        description="Código de prueba · 123456"+chr(10)+"No se ha enviado ningún correo."
        ic="shield-check"
        lines=["Ingresar código","Reenviar código"]
    else if dest="reset"
        title="Correo verificado"
        description="Simula el cambio de contraseña para usuario@example.com. Tu contraseña real seguirá igual."
        ic="shield-check"
        lines=["Simular cambio","Cancelar"]
    else if dest="recovered"
        title="Prueba completada"
        description="Tu contraseña real sigue igual. Puedes volver al menú."
        ic="check"
        lines=["Listo"]
    else if dest="player"
        title=text(m.playing.name)
        description="Opciones de reproducción"
        ic="monitor-play"
        lines=["Audio y opciones","Reportar problema","Comprobar conexión","Continuar viendo"]
    else if dest="issue"
        title="Reportar problema"
        description="Elige qué ocurre. Lo enviaremos a soporte con el título y los datos del reproductor."
        ic="chat-text"
        lines=m.issues
    else if dest="sent"
        title="Gracias por avisar"
        description=m.viewerReport
        ic="check"
        lines=["Listo"]
    else if dest="receipt"
        title="Reporte preparado"
        description=m.viewerReport+chr(10)+"Solo se simuló el envío."
        ic="check"
        lines=["Listo"]
    end if
    m.viewerLines=lines
    image(root,"pkg:/images/"+ic+".png",115,282,78,78,"scaleToFit")
    shape(root,115,398,92,6,"0xD60836FF")
    viewerText(title,110,427,745,172,55,true)
    viewerText(description,115,613,738,235,30,false)
    topY=540-lines.count()*51
    for i=0 to lines.count()-1
        y=topY+i*102
        color="0x19191EFF"
        if i=m.viewerIndex then color="0x370E1BFF"
        shape(root,929,y,870,86,color)
        if i=m.viewerIndex
            frame(root,929,y,870,86)
            shape(root,929,y,6,86,"0xFF365DFF")
        end if
        x=969
        if (dest="profiles" or dest="manage") and i<m.viewerNames.count()
            image(root,"pkg:/images/avatar.png",964,y+13,60,60,"scaleToFit")
            x=1047
        end if
        viewerText(lines[i],x,y,1768-x,86,29,true)
    end for
    viewerText("↑ ↓   Elegir        OK   Confirmar        Atrás   Volver",115,952,1500,62,25,false)
end sub

sub verifyViewerCode(event)
    k=m.top.dialog
    if k=invalid then return
    value=k.text.trim()
    k.close=true
    m.top.setFocus(true)
    if event.getData()<>0 then return
    if value="123456"
        openViewer("reset")
    else
        toast("Código incorrecto. Prueba con 123456.")
    end if
end sub

sub nameViewer(rowPosition)
    m.editIndex=rowPosition
    k=CreateObject("roSGNode","KeyboardDialog")
    k.title="Nombre del perfil"
    if rowPosition>=0 then k.text=m.viewerNames[rowPosition].name
    k.buttons=["Guardar","Cancelar"]
    k.observeField("buttonSelected","saveProfileName")
    m.top.dialog=k
end sub

sub saveProfileName(event)
    k=m.top.dialog
    if k=invalid then return
    value=left(k.text.trim(),22)
    k.close=true
    m.top.setFocus(true)
    if event.getData()<>0 or value="" then return
    for i=0 to m.viewerNames.count()-1
        if i<>m.editIndex and lcase(m.viewerNames[i].name)=lcase(value)
            toast("Elige otro nombre.")
            return
        end if
    end for
    if m.editIndex<0
        m.viewerNames.push({name:value,genres:{},lang:"",ready:false})
        drawViewer()
    else
        m.viewerNames[m.editIndex].name=value
        backViewer()
    end if
    saveViewer()
end sub

sub runDiagnostic()
    if m.reqs.diagnostic<>invalid then return
    m.latency="Midiendo…"
    m.netClock=CreateObject("roTimespan")
    m.netClock.mark()
    callApi("diagnostic","/api/v1/health","diagnosisReady")
end sub

sub diagnosisReady(event)
    m.reqs.diagnostic=invalid
    m.latency="Sin respuesta"
    if event.getData().status=200 then m.latency=m.netClock.totalMilliseconds().toStr()+" ms"
    if m.viewerPage="diagnostic" then drawViewer()
end sub

sub viewerKey(key)
    if key="back"
        backViewer()
        return
    end if
    if key<>"OK"
        size=m.viewerLines.count()
        if key="up" or key="left" then m.viewerIndex=(m.viewerIndex+size-1) mod size
        if key="down" or key="right" then m.viewerIndex=(m.viewerIndex+1) mod size
        drawViewer()
        return
    end if
    dest=m.viewerPage
    i=m.viewerIndex
    if dest="profiles" or dest="manage"
        if i<m.viewerNames.count()
            if dest="manage"
                m.editIndex=i
                openViewer("edit")
            else
                m.viewerActive=i
                saveViewer()
                closeViewer()
                if not m.viewerNames[i].ready then openViewer("welcome")
            end if
        else if i=m.viewerNames.count() and i<5
            nameViewer(-1)
        else if dest="manage"
            backViewer()
        else
            openViewer("manage")
        end if
    else if dest="edit"
        if i=0
            nameViewer(m.editIndex)
        else
            openViewer("delete")
        end if
    else if dest="delete"
        if i=1
            m.viewerNames.delete(m.editIndex)
            if m.viewerActive>=m.editIndex then m.viewerActive=m.viewerActive-1
            if m.viewerActive<0 then m.viewerActive=0
            saveViewer()
            m.viewerTrail.pop()
        end if
        backViewer()
    else if dest="menu"
        choices=["","profiles","welcome","diagnostic","status","limit","recover","issue"]
        if i=0
            closeViewer()
            navigate({op:"go",state:{page:"0801"}})
        else
            openViewer(choices[i])
        end if
    else if dest="welcome"
        if i=m.genres.count()
            openViewer("language")
        else
            genre=m.genres[i]
            selected=m.viewerNames[m.viewerActive].genres
            selected[genre]=(selected[genre]<>true)
            saveViewer()
            drawViewer()
        end if
    else if dest="language"
        langs=["es","en",""]
        m.viewerNames[m.viewerActive].lang=langs[i]
        saveViewer()
        openViewer("pair")
    else if dest="pair"
        m.viewerNames[m.viewerActive].ready=true
        saveViewer()
        closeViewer()
        if i=0 and m.key="" then linkRoku()
    else if dest="diagnostic"
        if i=0
            runDiagnostic()
            drawViewer()
        else
            sendReport("Diagnóstico · "+m.latency)
        end if
    else if dest="recover"
        if i=0 then openViewer("otp") else backViewer()
    else if dest="otp"
        if i=0
            k=CreateObject("roSGNode","KeyboardDialog")
            k.title="Código de prueba · 123456"
            k.buttons=["Verificar","Cancelar"]
            k.observeField("buttonSelected","verifyViewerCode")
            m.top.dialog=k
        else
            toast("Código de prueba renovado · 123456")
        end if
    else if dest="reset"
        if i=0 then openViewer("recovered") else closeViewer()
    else if dest="recovered"
        closeViewer()
    else if dest="status"
        choices=["recommended","required","maintenance"]
        openViewer(choices[i])
    else if dest="recommended" or dest="required"
        if i=0
            toast("En Roku, abre Configuración → Sistema → Actualización del sistema.")
        else
            backViewer()
        end if
    else if dest="limit"
        if i=2
            closeViewer()
            navigate({op:"go",state:{page:"0802"}})
        else
            m.viewerReport="Desconexión de ejemplo · "+m.viewerLines[i]
            openViewer("receipt")
        end if
    else if dest="player"
        if i=0
            closeViewer()
            optionsVideo()
        else if i=1
            openViewer("issue")
        else if i=2
            openViewer("diagnostic")
        else
            closeViewer()
        end if
    else if dest="issue"
        sendReport(m.issues[i])
    else if dest="receipt" or dest="sent"
        closeViewer()
    else
        backViewer()
    end if
end sub
