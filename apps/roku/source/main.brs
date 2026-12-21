sub Main()
    screen = CreateObject("roSGScreen")
    port = CreateObject("roMessagePort")
    screen.SetMessagePort(port)
    screen.CreateScene("XstreamScene")
    screen.Show()
    while true
        event = Wait(0, port)
        if Type(event) = "roSGScreenEvent"
            if event.IsScreenClosed() then exit while
        end if
    end while
end sub
