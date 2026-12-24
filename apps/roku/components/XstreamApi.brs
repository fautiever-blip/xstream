sub init()
    m.top.functionName = "request"
end sub

sub request()
    port = CreateObject("roMessagePort")
    transfer = CreateObject("roUrlTransfer")
    transfer.SetMessagePort(port)
    transfer.SetCertificatesFile("common:/certs/ca-bundle.crt")
    transfer.SetUrl(m.top.url + transfer.Escape(m.top.query))
    transfer.AddHeader("Accept", "application/json")
    if m.top.bearer <> "" then transfer.AddHeader("Authorization", "Bearer " + m.top.bearer)
    if m.top.jsonBody <> ""
        transfer.AddHeader("Content-Type", "application/json")
        sent = transfer.AsyncPostFromString(m.top.jsonBody)
    else
        sent = transfer.AsyncGetToString()
    end if
    response = { status: 0, data: invalid }
    if sent
        timeout = 15000
        if Instr(1, m.top.url, "/playback/") > 0 then timeout = 98000
        if Instr(1, m.top.url, "/preload") > 0 then timeout = 8000
        event = Wait(timeout, port)
        if Type(event) = "roUrlEvent"
            response.status = event.GetResponseCode()
            body = event.GetString()
            if body <> "" then response.data = ParseJson(body)
        else
            transfer.AsyncCancel()
        end if
    end if
    m.top.result = response
end sub
