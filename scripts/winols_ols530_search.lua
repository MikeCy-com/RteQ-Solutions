-- RTEQ / EVC WinOLS OLS530 read-only project search, version 1.
-- Requires purchased WinOLS + licensed OLS530 Lua plugin on a Windows machine.
-- Uses EVC-documented ReadDirectory, fromJSON, toJSON, NewProject, projectImport,
-- projectFindSimilarProjectsSql, projectClose, MessagePump and Sleep.
--
-- NOT validated on a licensed WinOLS machine. Run ONLY on an isolated testing
-- workstation / disposable projects until acceptance tests have passed.
-- Do not apply calibration changes, export binaries, or deliver files here.
-- A match percentage is an untrusted search suggestion, NOT approval.

local root = os.getenv("RTEQ_WINOLS_TICKET_DIR")
local client_name = os.getenv("RTEQ_WINOLS_CLIENT_NAME")
if not root or root == "" then
    error("RTEQ_WINOLS_TICKET_DIR must be set before starting the OLS530 script")
end

if not client_name or client_name == "" then
    error("RTEQ_WINOLS_CLIENT_NAME must point to an approved isolated WinOLS project client.")
end

local function read_all(path)
    local file = io.open(path, "rb")
    if not file then return nil end
    local body = file:read("*all")
    file:close()
    return body
end

local function write_result(path, result)
    local temporary = path .. ".tmp"
    local file = io.open(temporary, "wb")
    if not file then return false end
    file:write(toJSON(result))
    file:close()
    os.remove(path) -- clear stale output only if this worker owns this ticket
    return os.rename(temporary, path)
end

local function search_ticket(ticket)
    if type(ticket) ~= "table" or ticket.protocol ~= "rteq-winols-ticket-v1" or
        type(ticket.original_file) ~= "string" or ticket.original_file == "" or
        type(ticket.job_id) ~= "string" or type(ticket.result_file) ~= "string" or
        type(ticket.expires_epoch) ~= "number" or
        ticket.expires_epoch <= os.time() then
        return {status="failed", message="Invalid local ticket", candidates={}}
    end
    local result = {status="failed", message="WinOLS project search failed", candidates={}}
    local created = false
    local previous_client = SetClient()
    local ok, err = pcall(function()
        if SetClient(client_name) ~= TRUE then
            error("The approved WinOLS client is not accessible.")
        end
        NewProject()
        created = true
        -- EVC API returns numeric TRUE/FALSE (1/0); in Lua, 0 is truthy.
        if projectImport(ticket.original_file, eFiletypeBinary) ~= TRUE then
            error("WinOLS project import failed")
        end
        -- Similarity search is EVC's documented OLS530 function and runs
        -- on the current licensed WinOLS client/project database.
        local matches = projectFindSimilarProjectsSql(90, 15, ePrjFilename)
        if type(matches) ~= "table" then error("WinOLS similarity search failed") end
        local candidates = {}
        local length = math.floor(#matches / 2)
        for i=1, length do
            local similarity = tonumber(matches[(i-1)*2+1]) or -1
            local filename = tostring(matches[(i-1)*2+2] or "")
            if similarity >= 90 and similarity <= 100 and filename ~= "" then
                table.insert(candidates, {
                    source_ref="MATCH:" .. ticket.job_id .. ":" .. tostring(i),
                    similarity_percent=similarity,
                    checksum_verified=false,
                    rights_verified=false
                })
            end
        end
        if #candidates == 0 then
            result = {status="no_match", message="No sufficiently similar project found", candidates={}}
        else
            result = {status="candidates", message="Review required: similarity is not compatibility", candidates=candidates}
        end
    end)
    if created then pcall(function() projectClose(FALSE) end) end
    if previous_client and previous_client ~= "" then
        pcall(function() SetClient(previous_client) end)
    end
    if not ok then
        -- Never include raw WinOLS error messages or private paths in RTEQ.
        result = {status="failed", message="WinOLS project search failed", candidates={}}
    end
    return result
end

local function run_once()
    local folders = ReadDirectory(root .. "\\*")
    if type(folders) ~= "table" then return end
    for _, name in ipairs(folders) do
        if string.match(name, "^[A-Za-z0-9%-]+$") and #name >= 8 and #name <= 80 then
            local ticket_path = root .. "\\" .. name .. "\\winols-ticket.json"
            local result_path = root .. "\\" .. name .. "\\winols-result.json"
            local expected_original = root .. "\\" .. name .. "\\original.bin"
            if read_all(result_path) == nil then
                local raw = read_all(ticket_path)
                if raw then
                    local parsed_ok, ticket = pcall(fromJSON, raw)
                    if parsed_ok and type(ticket) == "table" and
                        ticket.ticket_id == name and type(ticket.job_id) == "string" and
                        ticket.result_file == result_path and
                        ticket.original_file == expected_original and
                        type(ticket.expires_epoch) == "number" and
                        ticket.expires_epoch > os.time() then
                        local result = search_ticket(ticket)
                        write_result(result_path, result)
                    end
                end
            end
        end
    end
end

while true do
    pcall(run_once)
    MessagePump()
    Sleep(5000)
end
