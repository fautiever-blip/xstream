' Channel rows come from the existing guide for the selected filter, including
' favorites and search. Keep the focus and only move the visible window.
sub resetRows()
    if m.reqs.guideBlock<>invalid
        m.reqs.guideBlock.unobserveField("result")
        m.reqs.guideBlock=invalid
    end if
    m.guideCache=invalid
end sub

sub initRows()
    if m.buttons.channel0=invalid then return
    g={home:false, search:false, rows:{}, total:0, first:0, size:9, x:438, y:142, w:566, step:86, pending:-1, tune:false}
    g.home=(m.state.page="0201")
    g.search=(m.state.page="0303")
    g.layer=m.fixed.createChild("Group")
    if g.home
        g.size=7
        g.x=1410
        g.y=210
        g.w=400
        g.step=88
    else if g.search
        g.x=1034
    end if
    if m.buttons.prev<>invalid then g.first=m.buttons.prev.action.state.offset+g.size
    g.leftTarget=m.buttons.channel0.edges.left
    m.guideCache=g
    cacheBlock(m.view,g.first)
    if g.home
        fetchBlock(g.first)
    else
        rowsReady()
    end if
end sub

sub cacheBlock(viewData,offset)
    g=m.guideCache
    if viewData.controls=invalid or viewData.nodes=invalid then return
    x=438
    y=142
    stride=86
    if g.search then x=1034
    if viewData.page="0201"
        x=1410
        y=210
        stride=88
    end if
    for each n in viewData.nodes
        if n[0]="label" and n[1]=x+414 and n[2]=40 then g.total=int(val(n[5]))
    end for
    for each b in viewData.controls
        if left(b.id,7)="channel"
            rowPosition=val(mid(b.id,8))
            yy=y+rowPosition*stride
            row={action:b.action, favorite:b.favorite, name:"", number:"", logo:"broadcast", star:false}
            for each n in viewData.nodes
                if n[2]>=yy and n[2]<yy+stride
                    dx=n[1]-x
                    if n[0]="label" and dx=9 then row.number=n[5]
                    if n[0]="label" and dx=154 then row.name=n[5]
                    if n[0]="image" and dx=75 then row.logo=n[5]
                    if n[5]="star-active" and dx>300 then row.star=true
                end if
            end for
            g.rows[rowIndexText(offset+rowPosition)]=row
        end if
    end for
end sub

function rowIndexText(value) as String
    return int(value).toStr()
end function

function loopRow(i) as Integer
    total=m.guideCache.total
    return ((i mod total)+total) mod total
end function

sub fetchBlock(index)
    if m.reqs.guideBlock<>invalid then return
    g=m.guideCache
    g.loading=int(index/9)*9
    body={client:6,page:"0302",origin:"0302",offset:g.loading,hevc:m.supportsHevc}
    if not g.home then body.item=text(m.state.item)
    if g.search
        body.page="0303"
        body.q=text(m.state.q)
    end if
    callApi("guideBlock","/api/v1/tv/view","blockLoaded",body,m.key)
end sub

sub blockLoaded(event)
    if m.reqs.guideBlock=invalid then return
    if event.getNode()<>m.reqs.guideBlock.id then return
    m.reqs.guideBlock=invalid
    r=event.getData()
    g=m.guideCache
    if g=invalid then return
    if r.status=200 and r.data<>invalid
        cacheBlock(r.data,g.loading)
        if g.total>0 and g.rows[rowIndexText(g.loading)]<>invalid
            rowsReady()
            return
        end if
    end if
    if g.pending>=0 then toast("No se pudo cargar la guía. Intenta de nuevo.")
    g.pending=-1
end sub

sub primeRows()
    g=m.guideCache
    for each idx in [loopRow(g.first+g.size),loopRow(g.first-1)]
        if g.rows[rowIndexText(idx)]=invalid
            fetchBlock(idx)
            return
        end if
    end for
end sub

sub rowsReady()
    g=m.guideCache
    if g.total<1 then return
    if g.pending>=0
        finishRow()
        return
    end if
    if (m.browsing or not isChannel()) and g.paintedFirst<>g.first then paintRows()
    primeRows()
end sub

sub moveRow(delta,tune)
    g=m.guideCache
    if g=invalid then return
    if g.total<1
        fetchBlock(g.first)
        return
    end if
    rowPosition=g.first
    if left(m.focus,7)="channel" then rowPosition=loopRow(rowPosition+val(mid(m.focus,8)))
    if g.pending>=0
        rowPosition=g.pending
    else if tune and m.playing<>invalid
        for each k in g.rows
            if g.rows[k].action.item=m.playing.item
                rowPosition=val(k)
                exit for
            end if
        end for
    end if
    g.pending=loopRow(rowPosition+delta)
    g.tune=tune
    g.newFirst=g.first
    if g.total<=g.size
        g.newFirst=0
    else if loopRow(g.pending-g.first)>=g.size
        g.newFirst=g.pending
        if delta>0 then g.newFirst=loopRow(g.pending-g.size+1)
    end if
    finishRow()
end sub

sub finishRow()
    g=m.guideCache
    for i=0 to g.size-1
        idx=loopRow(g.newFirst+i)
        if g.rows[rowIndexText(idx)]=invalid
            fetchBlock(idx)
            return
        end if
    end for
    rowPosition=g.pending
    g.pending=-1
    g.first=g.newFirst
    m.focus="channel"+rowIndexText(loopRow(rowPosition-g.first))
    if g.tune
        startVideo(g.rows[rowIndexText(rowPosition)].action)
    else if g.paintedFirst=g.first
        drawFocus()
    else
        paintRows()
    end if
    if g.rows.count()>72
        for each k in g.rows.keys()
            if loopRow(val(k)-g.first)>25 and loopRow(g.first-val(k))>25 then g.rows.delete(k)
        end for
    end if
    primeRows()
end sub

sub paintRows()
    g=m.guideCache
    if g=invalid then return
    clear(g.layer)
    g.paintedFirst=g.first
    height=865
    hintY=927
    fs=27
    if g.home
        height=731
        hintY=856
        fs=23
    end if
    shape(g.layer,g.x,g.y-8,g.w,height,"0x101016FF")
    for i=0 to g.size-1
        if i>=g.total then exit for
        row=g.rows[rowIndexText(loopRow(g.first+i))]
        if row=invalid then g.paintedFirst=-1
        if row<>invalid
            yy=g.y+i*g.step
            bg="0x25252DFF"
            if m.playing<>invalid
                if m.playing.item=row.action.item then bg="0x370E1BFF"
            end if
            node=shape(g.layer,g.x,yy,g.w,g.step-11,bg)
            m.fills[rowIndexText(g.x)+"_"+rowIndexText(yy)]={node:node,base:bg}
            if bg="0x370E1BFF" then shape(g.layer,g.x,yy,6,g.step-11,"0xD60836FF")
            numberLabel=label(g.layer,row.number,g.x+9,yy,61,g.step-11,21,"DMSans-Bold","0xB6B6C1FF")
            numberLabel.vertAlign="center"
            numberLabel.horizAlign="center"
            uri=row.logo
            if left(uri,8)<>"https://" then uri="pkg:/images/broadcast.png"
            image(g.layer,uri,g.x+75,yy+11,65,52,"scaleToFit")
            titleLabel=label(g.layer,row.name,g.x+154,yy,g.w-192,g.step-11,fs,"DMSans-Bold")
            titleLabel.vertAlign="center"
            if row.star then image(g.layer,"pkg:/images/star-active.png",g.x+g.w-35,yy+24,27,27,"scaleToFit")
            id="channel"+rowIndexText(i)
            m.buttons[id]={id:id,action:row.action,favorite:row.favorite,edges:{left:g.leftTarget},box:[g.x,yy,g.w,g.step-11]}
        end if
    end for
    hint=label(g.layer,"↑ ↓   Canales    OK   Ver    →   Reportar",g.x,hintY,g.w,60,21,"DMSans-Medium","0xB6B6C1FF")
    hint.horizAlign="center"
    drawFocus()
end sub

sub enterContent()
    dest=m.last
    if m.buttons[dest]=invalid then dest=m.view.focus
    if left(dest,3)="nav" then return
    m.focus=dest
    drawFocus()
end sub

function followRail(dest) as Boolean
    if dest=invalid then return false
    if left(dest,3)<>"nav" or m.buttons[dest]=invalid then return false
    act=m.buttons[dest].action
    if act.state=invalid or act.op="go" then return false
    if act.state.page=m.state.page then return false
    if m.reqs.view<>invalid
        m.reqs.view.unobserveField("result")
        m.reqs.view=invalid
    end if
    if act.op="home" then m.stack=[]
    m.focus=dest
    m.last=""
    m.state=act.state
    m.changingSection=true
    m.enterSection=false
    drawFocus()
    loadView()
    return true
end function
