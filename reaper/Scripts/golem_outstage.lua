-- SPDX-License-Identifier: GPL-3.0-or-later
--[[ L'ÉTAGE DE SORTIE sous REAPER (docs/output-stage.md §12) — un module, chargé par dofile depuis golem_rig (à
  chaque build et à chaque mixer_apply), golem_watch (le tick), golem_perfrec et golem_preview (qui doivent savoir
  quelle piste est une SORTIE maintenant que les sources ne vont plus droit à la carte).

  Par destination (une paire stéréo « a-b » du patch) :
    « golem Out a-b »     le BUS, armé (I_RECMODE 2) : golem_bus pre (mono) -> EQ de salle -> comp -> limiteur ->
                          golem_bus post (mesure) ; il porte LE send matériel vers la paire, et le Dim sur son D_VOL.
    « golem Reverb a-b »  retour AUX, armé : gfx-reverb 100 % mouillé (Kill Dry), D_VOL = niveau de retour, -> bus.
    « golem Delay a-b »   idem avec gfx-delay.
  Chaque SOURCE (lane, service) : son send matériel vers la paire devient un send vers le bus — LE TRIM RESTE SUR CE
  SEND (D_VOL), le mixer ne change pas de sens —, plus un send post-fader vers chaque AUX (trim × envoi). Le clic n'a
  jamais d'envoi AUX. Une sortie MONO (« 1 », « 2 ») n'est pas reprise en v1 : elle garde son send matériel.

  Le recâblage est IDEMPOTENT : une piste de service qui recrée son send matériel (le clic quand sa sortie change,
  une piste neuve) est reprise au tick suivant de golem_watch. Le module ne touche AUCUN FX d'une piste de lane :
  seulement les sends des sources et les FX de ses propres pistes.
]]--
local M = {}

M.BUS_PREFIX, M.REV_PREFIX, M.DLY_PREFIX = "golem Out ", "golem Reverb ", "golem Delay "
M.REC_TRACK = "Recording"
-- id de source mixer des pistes de service (le même tableau que golem_rig, bridge/mixer.py)
M.SERVICE_TRACKS = { backing = "Backing Track", sample = "Sample", drums = "Drums", looper = "Looper", click = "Click",
                     ["std-keys"] = "Standard Keys", ["std-bass"] = "Standard Bass",
                     ["std-drums"] = "Standard Drums", ["std-guitar"] = "Standard Guitar" }
local SANDBOX_PREFIX = "Sandbox #Input "
local NEVER_SENT = { click = true }
local BUS_JS = { "JS:golem/golem_bus", "JS: golem/golem_bus", "JS:golem/golem_bus.jsfx" }
local SAFETY_JS = { "JS:golem/golem_safety", "JS: golem/golem_safety", "JS:golem/golem_safety.jsfx" }
-- golem_bus « pre » JUSTE AVANT le limiteur : la réduction mesurée est celle du limiteur seul, pas une coupure de
-- l'EQ de salle ou le travail du comp (relecture 2026-11-28) ; le Mono y reste avant le limiteur, là où il compte
local ORDER = { "__os_eq", "__os_comp", "__os_pre", "__os_lim", "__os_post" }
local _warned = {}                       -- un plugin manquant se dit UNE fois par chargement, pas à chaque fader

-- ── utilitaires ───────────────────────────────────────────────────────────────────────────────────────────────
local function name_of(tr) local _, n = reaper.GetSetMediaTrackInfo_String(tr, "P_NAME", "", false); return n or "" end
local function find_track(nm)
  for i = 0, reaper.CountTracks(0) - 1 do
    local tr = reaper.GetTrack(0, i)
    if name_of(tr) == nm then return tr end
  end
  return nil
end
local function dblin(db) if db == nil then return 1 end if db <= -60 then return 0 end return 10 ^ (db / 20) end
local function dest_of(tr, si)
  local ok, d = pcall(reaper.GetTrackSendInfo_Value, tr, 0, si, "P_DESTTRACK")
  if ok and d and reaper.ValidatePtr2(0, d, "MediaTrack*") then return d end
  if reaper.BR_GetMediaTrackSendInfo_Track then
    local ok2, d2 = pcall(reaper.BR_GetMediaTrackSendInfo_Track, tr, 0, si, 1)
    if ok2 and d2 then return d2 end
  end
  return nil
end

function M.is_bus_name(nm) return nm:sub(1, #M.BUS_PREFIX) == M.BUS_PREFIX end
function M.is_aux_name(nm) return nm:sub(1, #M.REV_PREFIX) == M.REV_PREFIX or nm:sub(1, #M.DLY_PREFIX) == M.DLY_PREFIX end
function M.is_stage_name(nm) return M.is_bus_name(nm) or M.is_aux_name(nm) end
local function aux_name(unit, pair) return (unit == "reverb" and M.REV_PREFIX or M.DLY_PREFIX) .. pair end

-- l'index du send de `tr` vers un BUS de l'étage (et le bus), sinon nil
function M.bus_send(tr)
  for si = 0, reaper.GetTrackNumSends(tr, 0) - 1 do
    local d = dest_of(tr, si)
    if d and M.is_bus_name(name_of(d)) then return si, d end
  end
  return nil
end

-- UNE SORTIE = une piste qui atteint la carte : un send matériel, ou un send vers un bus de l'étage. Le bus lui-même
-- en est une aussi (send matériel) : golem_perfrec l'écarte par son nom, il ne faut pas enregistrer la correction de
-- salle (§9).
function M.is_output(tr)
  return reaper.GetTrackNumSends(tr, 1) > 0 or M.bus_send(tr) ~= nil
end

-- {D_VOL, B_MUTE} de la sortie d'une piste : le send vers le bus s'il existe (le trim y vit), sinon le send matériel
function M.out_level(tr)
  local si = M.bus_send(tr)
  if si then return reaper.GetTrackSendInfo_Value(tr, 0, si, "D_VOL"), reaper.GetTrackSendInfo_Value(tr, 0, si, "B_MUTE") end
  if reaper.GetTrackNumSends(tr, 1) > 0 then
    return reaper.GetTrackSendInfo_Value(tr, 1, 0, "D_VOL"), reaper.GetTrackSendInfo_Value(tr, 1, 0, "B_MUTE")
  end
  return 1, 0
end

-- l'id de source mixer d'une piste (« Sandbox #Input 1/merge » -> in1, « Click » -> click), sinon nil
function M.src_of(nm)
  local n = nm:match("^" .. SANDBOX_PREFIX .. "(%d+)")
  if n then return "in" .. n end
  for s, t in pairs(M.SERVICE_TRACKS) do if nm == t then return s end end
  return nil
end

-- « a-b » d'un I_DSTCHAN matériel stéréo (0 -> « 1-2 », 2 -> « 3-4 ») ; nil pour une sortie mono (bit 1024)
local function pair_of_dst(dst)
  dst = math.floor(dst or 0)
  if dst >= 1024 then return nil end
  return tostring(dst + 1) .. "-" .. tostring(dst + 2)
end

-- ── mini JSON (copié de golem_rig.lua) ───────────────────────────────────────────────────────────────────────
local function json_decode(str)
  local pos = 1
  local function skip() pos = str:find("[^ \t\r\n]", pos) or (#str + 1) end
  local parse_val
  local function parse_str()
    pos = pos + 1; local buf = {}
    while pos <= #str do
      local c = str:sub(pos, pos)
      if c == '"' then pos = pos + 1; return table.concat(buf)
      elseif c == "\\" then
        local n = str:sub(pos + 1, pos + 1)
        local map = { n = "\n", t = "\t", r = "\r", ['"'] = '"', ["\\"] = "\\", ["/"] = "/" }
        buf[#buf + 1] = map[n] or n; pos = pos + 2
      else buf[#buf + 1] = c; pos = pos + 1 end
    end
  end
  local function parse_arr()
    pos = pos + 1; local arr = {}; skip()
    if str:sub(pos, pos) == "]" then pos = pos + 1; return arr end
    while true do
      arr[#arr + 1] = parse_val(); skip()
      local c = str:sub(pos, pos); pos = pos + 1
      if c == "]" then break end; skip()
    end
    return arr
  end
  local function parse_obj()
    pos = pos + 1; local obj = {}; skip()
    if str:sub(pos, pos) == "}" then pos = pos + 1; return obj end
    while true do
      skip(); local k = parse_str(); skip(); pos = pos + 1
      skip(); obj[k] = parse_val(); skip()
      local c = str:sub(pos, pos); pos = pos + 1
      if c == "}" then break end
    end
    return obj
  end
  parse_val = function()
    skip(); local c = str:sub(pos, pos)
    if c == '"' then return parse_str()
    elseif c == "{" then return parse_obj()
    elseif c == "[" then return parse_arr()
    elseif c == "t" then pos = pos + 4; return true
    elseif c == "f" then pos = pos + 5; return false
    elseif c == "n" then pos = pos + 4; return nil
    else local s, e = str:find("^-?%d+%.?%d*[eE]?[-+]?%d*", pos); local n = tonumber(str:sub(s, e)); pos = e + 1; return n end
  end
  return parse_val()
end
M.json_decode = json_decode

-- la charge que le bridge a écrite (presets/.output-stage.json) ; nil si absente — rien n'est alors touché
function M.read(root)
  local f = io.open(root .. "/presets/.output-stage.json", "r")
  if not f then return nil end
  local raw = f:read("*a"); f:close()
  local ok, d = pcall(json_decode, raw)
  if ok and type(d) == "table" and type(d.dests) == "table" then return d end
  return nil
end

-- ── FX de nos pistes ──────────────────────────────────────────────────────────────────────────────────────────
local function fx_by_tag(tr, tag)
  for i = 0, reaper.TrackFX_GetCount(tr) - 1 do
    local ok, nm = reaper.TrackFX_GetNamedConfigParm(tr, i, "renamed_name")
    if ok and nm == "golem:" .. tag then return i end
  end
  return -1
end
local function add_tagged(tr, names, tag)
  for _, nm in ipairs(names) do
    if nm and nm ~= "" then
      local fx = reaper.TrackFX_AddByName(tr, nm, false, -1)
      if fx and fx >= 0 then
        reaper.TrackFX_Show(tr, fx, 2)                      -- jamais de fenêtre flottante (golem_rig add_fx)
        reaper.TrackFX_SetNamedConfigParm(tr, fx, "renamed_name", "golem:" .. tag)
        return fx, nm
      end
    end
  end
  return -1
end
-- un plugin golem-fx par son nom REAPER (« VST3: GoleM FX EQ (GoleM) ») ; le nom court en repli (un « (mono) »
-- ajouté par REAPER sous Windows, docs/golem-fx-reaper.md)
local function plugin_names(full)
  if not full or full == "" then return {} end
  local short = (full or ""):gsub("^VST3: ", ""):gsub(" %(GoleM%)$", "")
  return { full, short }
end
-- pose des paramètres normalisés PAR NOM, seulement s'ils ont bougé (un drag de fader repasse ici ~8 fois/s). Une
-- signature des valeurs en P_EXT de la piste : rien de changé = aucun parcours des noms de paramètres.
local function params_sig(params)
  local keys = {}
  for k in pairs(params) do keys[#keys + 1] = k end
  table.sort(keys)
  local out = {}
  for _, k in ipairs(keys) do out[#out + 1] = k .. "=" .. string.format("%.4f", params[k]) end
  return table.concat(out, ";")
end
local function set_params(tr, fx, params, tag)
  if not params then return 0 end
  local key = "P_EXT:golem_os_sig" .. (tag or "")
  local sig = params_sig(params) .. "@" .. tostring(reaper.TrackFX_GetFXGUID and reaper.TrackFX_GetFXGUID(tr, fx) or fx)
  local _, old = reaper.GetSetMediaTrackInfo_String(tr, key, "", false)
  if old == sig then return 0 end
  local n = 0
  for p = 0, reaper.TrackFX_GetNumParams(tr, fx) - 1 do
    local _, pn = reaper.TrackFX_GetParamName(tr, fx, p, "")
    local want = params[pn]
    if want ~= nil then
      local cur = reaper.TrackFX_GetParamNormalized(tr, fx, p)
      if math.abs((cur or 0) - want) > 0.0005 then reaper.TrackFX_SetParamNormalized(tr, fx, p, want); n = n + 1 end
    end
  end
  reaper.GetSetMediaTrackInfo_String(tr, key, sig, true)
  return n
end
-- le repli golem_safety (gfx-limiter absent) sur un BUS ou sur Recording : jamais le fondu de rebuild (il couperait
-- clic, backing et prise à chaque rappel), le relâchement d'un bus (~80 ms) au lieu des 15 ms d'une lane
local function is_safety(tr, fx)
  local ok, ident = reaper.TrackFX_GetNamedConfigParm(tr, fx, "fx_ident")
  if ok and ident and ident:find("golem_safety", 1, true) then return true end
  local _, nm = reaper.TrackFX_GetFXName(tr, fx, "")
  return (nm or ""):find("golem_safety", 1, true) ~= nil or (nm or ""):find("Safety", 1, true) ~= nil
end
local function safety_as_bus(tr, fx, log, where)
  if reaper.TrackFX_GetParam(tr, fx, 2) ~= 1 then reaper.TrackFX_SetParam(tr, fx, 2, 1) end
  if math.abs(reaper.TrackFX_GetParam(tr, fx, 1) - 80) > 0.01 then reaper.TrackFX_SetParam(tr, fx, 1, 80) end
  if not _warned["safety:" .. where] then
    _warned["safety:" .. where] = true
    log("⚠⚠ étage de sortie : gfx-limiter ABSENT — repli golem_safety sur « " .. where .. " » (sans fondu, 80 ms)")
  end
end
local function set_enabled(tr, fx, on)
  if fx >= 0 and reaper.TrackFX_GetEnabled(tr, fx) ~= on then reaper.TrackFX_SetEnabled(tr, fx, on) end
end
local function set_slider(tr, fx, p, v)
  if fx >= 0 then
    local cur = reaper.TrackFX_GetParam(tr, fx, p)
    if math.abs((cur or 0) - v) > 0.0001 then reaper.TrackFX_SetParam(tr, fx, p, v) end
  end
end

-- ── nos pistes : armées, sans Master, sans MIDI ───────────────────────────────────────────────────────────────
local function ensure_stage_track(nm, log)
  local tr = find_track(nm)
  if not tr then
    local idx = reaper.CountTracks(0)
    reaper.InsertTrackAtIndex(idx, false)
    tr = reaper.GetTrack(0, idx)
    reaper.GetSetMediaTrackInfo_String(tr, "P_NAME", nm, true)
    reaper.SetMediaTrackInfo_Value(tr, "I_NCHAN", 2)
    reaper.SetMediaTrackInfo_Value(tr, "I_RECINPUT", -1)         -- aucune entrée : il ne reçoit que des sends
    reaper.SetMediaTrackInfo_Value(tr, "D_VOL", 1)
    reaper.SetMediaTrackInfo_Value(tr, "B_MUTE", 0)
    log("étage de sortie : piste créée « " .. nm .. " »")
  end
  -- ⚠ ARMÉE, SINON HORS DU GRAPHE VIVANT (docs/pitfalls/reaper.md) ; I_RECMODE 2 = « aucun » : jamais un fichier
  if reaper.GetMediaTrackInfo_Value(tr, "I_RECARM") ~= 1 or reaper.GetMediaTrackInfo_Value(tr, "I_RECMODE") ~= 2 then
    reaper.SetMediaTrackInfo_Value(tr, "I_RECMODE", 2)
    reaper.SetMediaTrackInfo_Value(tr, "I_RECMON", 1)
    reaper.SetMediaTrackInfo_Value(tr, "I_RECARM", 1)
  end
  if reaper.GetMediaTrackInfo_Value(tr, "B_MAINSEND") ~= 0 then reaper.SetMediaTrackInfo_Value(tr, "B_MAINSEND", 0) end
  if reaper.GetMediaTrackInfo_Value(tr, "I_MIDIHWOUT") ~= -1 then reaper.SetMediaTrackInfo_Value(tr, "I_MIDIHWOUT", -1) end
  return tr
end

-- un send de `src` vers `dst` (créé s'il manque) ; rend son index. Audio seul (I_MIDIFLAGS 31), post-fader.
local function ensure_send(src, dst, srcchan)
  for si = 0, reaper.GetTrackNumSends(src, 0) - 1 do
    if dest_of(src, si) == dst then return si, false end
  end
  local si = reaper.CreateTrackSend(src, dst)                   -- l'index est la valeur RETOURNÉE (piège cat. 0)
  reaper.SetTrackSendInfo_Value(src, 0, si, "I_SENDMODE", 0)
  reaper.SetTrackSendInfo_Value(src, 0, si, "I_SRCCHAN", srcchan or 0)
  reaper.SetTrackSendInfo_Value(src, 0, si, "I_DSTCHAN", 0)
  reaper.SetTrackSendInfo_Value(src, 0, si, "I_MIDIFLAGS", 31)
  return si, true
end
local function drop_sends_to(src, pred)
  for si = reaper.GetTrackNumSends(src, 0) - 1, 0, -1 do
    local d = dest_of(src, si)
    if d and pred(name_of(d)) then reaper.RemoveTrackSend(src, 0, si) end
  end
end

-- le send matériel du bus vers sa paire (un seul, purgé s'il diverge)
local function ensure_hw(tr, pair)
  local a = tonumber(pair:match("^(%d+)%-"))
  local want = (a or 1) - 1
  local n = reaper.GetTrackNumSends(tr, 1)
  if not (n == 1 and math.floor(reaper.GetTrackSendInfo_Value(tr, 1, 0, "I_DSTCHAN")) == want) then
    for si = n - 1, 0, -1 do reaper.RemoveTrackSend(tr, 1, si) end
    local hw = reaper.CreateTrackSend(tr, nil)
    reaper.SetTrackSendInfo_Value(tr, 1, hw, "I_DSTCHAN", want)
  end
  -- POST-fader, explicitement : le mode par défaut d'une sortie matérielle est une préférence de REAPER, et le Dim vit
  -- sur le D_VOL de la piste — en pré-fader il ne ferait rien
  if reaper.GetTrackSendInfo_Value(tr, 1, 0, "I_SENDMODE") ~= 0 then reaper.SetTrackSendInfo_Value(tr, 1, 0, "I_SENDMODE", 0) end
  if reaper.GetTrackSendInfo_Value(tr, 1, 0, "I_SRCCHAN") ~= 0 then reaper.SetTrackSendInfo_Value(tr, 1, 0, "I_SRCCHAN", 0) end
end

-- ── le bus d'une destination : ses FX dans l'ordre fixe, ses réglages ─────────────────────────────────────────
-- `build` : seule la matérialisation (golem_rig, pendant son propre gel) crée des pistes et INSTANCIE des plugins ; un
-- geste de fader ou le tick ne font que poser des valeurs — jamais un VST3 chargé en plein morceau.
local function apply_bus(d, idx, log, build)
  local tr = build and ensure_stage_track(M.BUS_PREFIX .. d.pair, log) or find_track(M.BUS_PREFIX .. d.pair)
  if not tr then return nil end
  ensure_hw(tr, d.pair)
  local by = {}
  for _, u in ipairs(d.inserts or {}) do by[u.unit] = u end
  local want = { __os_pre = true, __os_post = true, __os_lim = true,
                 __os_eq = by.eq ~= nil, __os_comp = by.comp ~= nil }
  -- un insert retiré (une table classe 3 n'a ni EQ ni comp) disparaît
  for _, tag in ipairs(ORDER) do
    if build and not want[tag] then local fx = fx_by_tag(tr, tag); if fx >= 0 then reaper.TrackFX_Delete(tr, fx) end end
  end
  for _, tag in ipairs(ORDER) do
    if want[tag] and fx_by_tag(tr, tag) < 0 and not build then
      if not _warned[tag .. d.pair] then _warned[tag .. d.pair] = true; log("étage de sortie : " .. tag .. " absent — posé au prochain rappel") end
    elseif want[tag] and fx_by_tag(tr, tag) < 0 then
      local unit = tag:sub(6)
      local fx, got
      if tag == "__os_pre" or tag == "__os_post" then fx, got = add_tagged(tr, BUS_JS, tag)
      else
        local names = plugin_names(by[unit] and by[unit].plugin)
        if unit == "lim" then for _, s in ipairs(SAFETY_JS) do names[#names + 1] = s end end
        fx, got = add_tagged(tr, names, tag)
      end
      if fx < 0 then log("⚠ étage de sortie : " .. tag .. " introuvable sur « " .. name_of(tr) .. " »")
      else log("étage de sortie : + " .. tostring(got) .. " (" .. tag .. ")") end
    end
  end
  -- l'ordre fixe : EQ -> comp -> pre -> limiteur -> post (un déplacement garde l'instance)
  local pos = 0
  for _, tag in ipairs(ORDER) do
    local fx = fx_by_tag(tr, tag)
    if fx >= 0 then
      if fx ~= pos then reaper.TrackFX_CopyToTrack(tr, fx, tr, pos, true) end
      pos = pos + 1
    end
  end
  -- les réglages
  set_slider(tr, fx_by_tag(tr, "__os_pre"), 0, 0)
  set_slider(tr, fx_by_tag(tr, "__os_pre"), 1, idx)
  set_slider(tr, fx_by_tag(tr, "__os_pre"), 2, d.mono and 1 or 0)
  set_slider(tr, fx_by_tag(tr, "__os_post"), 0, 1)
  set_slider(tr, fx_by_tag(tr, "__os_post"), 1, idx)
  for _, u in ipairs(d.inserts or {}) do
    local fx = fx_by_tag(tr, "__os_" .. u.unit)
    if fx >= 0 then
      if is_safety(tr, fx) then safety_as_bus(tr, fx, log, name_of(tr))
      else set_params(tr, fx, u.params, u.unit) end
      set_enabled(tr, fx, u.unit == "lim" or u.on == true)        -- le limiteur ne s'éteint jamais
    end
  end
  -- le Dim : APRÈS le limiteur (le D_VOL d'une piste est post-FX), l'enregistrement ne le voit pas (§9)
  local vol = d.dim and dblin(d.dim_db or -20) or 1
  if math.abs(reaper.GetMediaTrackInfo_Value(tr, "D_VOL") - vol) > 0.0001 then reaper.SetMediaTrackInfo_Value(tr, "D_VOL", vol) end
  return tr
end

local function apply_aux(d, u, bus, log, build)
  local tr = build and ensure_stage_track(aux_name(u.unit, d.pair), log) or find_track(aux_name(u.unit, d.pair))
  if not tr then return nil end
  if reaper.GetTrackNumSends(tr, 1) > 0 then for si = reaper.GetTrackNumSends(tr, 1) - 1, 0, -1 do reaper.RemoveTrackSend(tr, 1, si) end end
  ensure_send(tr, bus, 0)
  local tag = "__os_" .. u.unit
  local fx = fx_by_tag(tr, tag)
  if fx < 0 and build then
    local got
    fx, got = add_tagged(tr, plugin_names(u.plugin), tag)
    if fx < 0 then log("⚠ étage de sortie : " .. tostring(u.plugin) .. " introuvable — " .. u.unit .. " muet")
    else log("étage de sortie : + " .. tostring(got) .. " (" .. tag .. ")") end
  end
  if fx >= 0 then set_params(tr, fx, u.params, u.unit); set_enabled(tr, fx, u.on == true) end
  -- le retour : D_VOL de la piste (post-FX, et le receive d'enregistrement est post-fader : il le suit), coupé si éteint
  local vol = dblin(u.return_db)
  if math.abs(reaper.GetMediaTrackInfo_Value(tr, "D_VOL") - vol) > 0.0001 then reaper.SetMediaTrackInfo_Value(tr, "D_VOL", vol) end
  local mute = (u.on == true and fx >= 0) and 0 or 1
  if reaper.GetMediaTrackInfo_Value(tr, "B_MUTE") ~= mute then reaper.SetMediaTrackInfo_Value(tr, "B_MUTE", mute) end
  return tr
end

-- ── le recâblage des sources ──────────────────────────────────────────────────────────────────────────────────
-- les paires bus de la charge : pair -> {bus, aux = {reverb = tr, delay = tr}}
local function stage_tracks(stage)
  local out = {}
  for _, d in ipairs(stage.dests or {}) do
    local bus = find_track(M.BUS_PREFIX .. d.pair)
    if bus then
      local aux = {}
      for _, u in ipairs(d.aux or {}) do aux[u.unit] = find_track(aux_name(u.unit, d.pair)) end
      out[d.pair] = { bus = bus, aux = aux }
    end
  end
  return out
end

local function is_source_track(nm)
  return nm ~= "" and not M.is_stage_name(nm) and nm ~= M.REC_TRACK and nm:sub(1, 10) ~= "Recording:"
end

-- Convertit chaque send matériel STÉRÉO vers une paire qui a un bus en un send vers ce bus (même D_VOL, même mute,
-- mêmes canaux source). Rend le nombre de pistes recâblées.
function M.rewire(stage, log)
  local st = stage_tracks(stage)
  if next(st) == nil then return 0 end
  local n = 0
  for i = 0, reaper.CountTracks(0) - 1 do
    local tr = reaper.GetTrack(0, i)
    local nm = name_of(tr)
    if is_source_track(nm) then
      for si = reaper.GetTrackNumSends(tr, 1) - 1, 0, -1 do
        local pair = pair_of_dst(reaper.GetTrackSendInfo_Value(tr, 1, si, "I_DSTCHAN"))
        local s = pair and st[pair]
        if s then
          local vol = reaper.GetTrackSendInfo_Value(tr, 1, si, "D_VOL")
          local mute = reaper.GetTrackSendInfo_Value(tr, 1, si, "B_MUTE")
          local srcchan = reaper.GetTrackSendInfo_Value(tr, 1, si, "I_SRCCHAN")
          local mode = reaper.GetTrackSendInfo_Value(tr, 1, si, "I_SENDMODE")
          reaper.RemoveTrackSend(tr, 1, si)
          drop_sends_to(tr, function(dn) return dn == M.BUS_PREFIX .. pair end)   -- un send d'avant : jamais deux
          local b = ensure_send(tr, s.bus, srcchan)
          reaper.SetTrackSendInfo_Value(tr, 0, b, "I_SENDMODE", mode)
          reaper.SetTrackSendInfo_Value(tr, 0, b, "D_VOL", vol)
          reaper.SetTrackSendInfo_Value(tr, 0, b, "B_MUTE", mute)
          n = n + 1
          log("étage de sortie : « " .. nm .. " » -> « " .. M.BUS_PREFIX .. pair .. " »")
        end
      end
    end
  end
  return n
end

-- Les envois AUX d'une source : un send post-fader vers chaque retour de sa paire, D_VOL = trim × envoi (POST-trim,
-- §6), coupé avec la source. Le clic n'en a jamais (ceux qui traîneraient sont retirés).
function M.apply_sends(tr, src, lv, stage)
  local bsi, bus = M.bus_send(tr)
  if not bsi then return end
  local pair = name_of(bus):sub(#M.BUS_PREFIX + 1)
  local st = stage_tracks(stage)[pair]
  if not st then return end
  if not src or NEVER_SENT[src] then
    drop_sends_to(tr, M.is_aux_name)
    return
  end
  local snd = (stage.sends or {})[src] or {}
  local trim = reaper.GetTrackSendInfo_Value(tr, 0, bsi, "D_VOL")
  local mute = reaper.GetTrackSendInfo_Value(tr, 0, bsi, "B_MUTE")
  local srcchan = reaper.GetTrackSendInfo_Value(tr, 0, bsi, "I_SRCCHAN")
  for unit, aux in pairs(st.aux) do
    if aux then
      local si = ensure_send(tr, aux, srcchan)
      local db = snd[unit]
      local vol = (db == nil) and 0 or trim * dblin(db)
      reaper.SetTrackSendInfo_Value(tr, 0, si, "D_VOL", vol)
      reaper.SetTrackSendInfo_Value(tr, 0, si, "B_MUTE", (mute == 1 or vol <= 0) and 1 or 0)
    end
  end
end

-- {db, mute} d'une source sur UNE piste : son send vers le bus (le trim), ses sends matériels qui restent (une sortie
-- mono), ses envois AUX, et le send vers Recording (le mix d'enregistrement suit le mix principal, docs/mixer.md).
function M.apply_trim(tr, lv, src, stage, send_dest)
  if not tr or not lv then return end
  local vol = nil
  if lv.db ~= nil then vol = (lv.db > -60) and dblin(lv.db) or 0 end
  local bsi = M.bus_send(tr)
  if bsi then
    if vol ~= nil then reaper.SetTrackSendInfo_Value(tr, 0, bsi, "D_VOL", vol) end
    if lv.mute ~= nil then reaper.SetTrackSendInfo_Value(tr, 0, bsi, "B_MUTE", lv.mute and 1 or 0) end
  end
  for si = 0, reaper.GetTrackNumSends(tr, 1) - 1 do
    if vol ~= nil then reaper.SetTrackSendInfo_Value(tr, 1, si, "D_VOL", vol) end
    if lv.mute ~= nil then reaper.SetTrackSendInfo_Value(tr, 1, si, "B_MUTE", lv.mute and 1 or 0) end
  end
  for si = 0, reaper.GetTrackNumSends(tr, 0) - 1 do
    local dest = (send_dest or dest_of)(tr, si)
    if dest and name_of(dest) == M.REC_TRACK then
      if vol ~= nil then reaper.SetTrackSendInfo_Value(tr, 0, si, "D_VOL", vol) end
      if lv.mute ~= nil then reaper.SetTrackSendInfo_Value(tr, 0, si, "B_MUTE", lv.mute and 1 or 0) end
    end
  end
  if stage then M.apply_sends(tr, src, lv, stage) end
end

-- le limiteur de la piste Recording (§9) : les prises sont du PCM entier 24 bits, une somme au-dessus de 0 dBFS y
-- écrête. Dernier FX, toujours actif.
function M.ensure_rec_limiter(stage, log, build)
  local rec = find_track(M.REC_TRACK)
  if not rec or not stage.rec_limiter then return end
  local fx = fx_by_tag(rec, "__os_reclim")
  if fx < 0 and build then
    local names = plugin_names(stage.rec_limiter.plugin)
    for _, s in ipairs(SAFETY_JS) do names[#names + 1] = s end
    local got
    fx, got = add_tagged(rec, names, "__os_reclim")
    if fx >= 0 then log("étage de sortie : + " .. tostring(got) .. " sur « Recording » (prises 24 bits)") end
  end
  if fx >= 0 then
    if fx ~= reaper.TrackFX_GetCount(rec) - 1 then
      -- cible = le NOMBRE de FX : la fin de chaîne sous les deux lectures possibles de l'index d'un déplacement
      reaper.TrackFX_CopyToTrack(rec, fx, rec, reaper.TrackFX_GetCount(rec), true)
      fx = fx_by_tag(rec, "__os_reclim")
    end
    if fx >= 0 then
      if is_safety(rec, fx) then safety_as_bus(rec, fx, log, M.REC_TRACK)
      else set_params(rec, fx, stage.rec_limiter.params, "reclim") end
      set_enabled(rec, fx, true)
    end
  end
end

-- les sends des retours AUX vers Recording : la réverbe et le delay SONT dans la prise (§6, §9). Monté par
-- golem_perfrec (receive de chaque sortie) ; ici rien à faire — un retour EST une sortie (send vers le bus).

-- ── l'application complète ────────────────────────────────────────────────────────────────────────────────────
-- `levels` : {src: {db, mute}} (les niveaux appliqués) ; `src_tracks(src)` : les pistes d'une source (golem_rig) ou
-- nil (tick : on retrouve la source par le nom de la piste).
-- `build` (golem_rig.materialize seulement, AVANT d'écrire la carte vivante) : crée les pistes, instancie les plugins,
-- efface ce qui n'a plus lieu d'être. Hors build (fader, tick) : JAMAIS une piste effacée — la carte vivante garde des
-- numéros de piste (IP_TRACKNUMBER) que la pédale EXP et les potards visent ; un AUX retiré est seulement coupé.
function M.apply(stage, levels, log, send_dest, build)
  if not stage or type(stage.dests) ~= "table" then return 0 end
  reaper.PreventUIRefresh(1)
  local pairs_on = {}
  for idx, d in ipairs(stage.dests) do
    local bus = apply_bus(d, idx - 1, log, build)
    if bus then
      local aux_want = {}
      for _, u in ipairs(d.aux or {}) do apply_aux(d, u, bus, log, build); aux_want[u.unit] = true end
      -- un AUX retiré (classe 3) : au build sa piste part, sinon elle se tait
      for _, unit in ipairs({ "reverb", "delay" }) do
        if not aux_want[unit] then
          local t = find_track(aux_name(unit, d.pair))
          if t and build then reaper.DeleteTrack(t); log("étage de sortie : « " .. aux_name(unit, d.pair) .. " » retirée")
          elseif t and reaper.GetMediaTrackInfo_Value(t, "B_MUTE") ~= 1 then reaper.SetMediaTrackInfo_Value(t, "B_MUTE", 1) end
        end
      end
    end
    pairs_on[d.pair] = true
  end
  -- une destination qui n'est plus dans le patch : ses sources retournent à la carte, ses pistes partent
  local stale = {}
  for i = 0, reaper.CountTracks(0) - 1 do
    local nm = name_of(reaper.GetTrack(0, i))
    local pair = M.is_bus_name(nm) and nm:sub(#M.BUS_PREFIX + 1) or nil
    if pair and not pairs_on[pair] then stale[#stale + 1] = pair end
  end
  if build then for _, pair in ipairs(stale) do M.unwire_pair(pair, log) end end   -- après le parcours : elle efface des pistes
  local n = M.rewire(stage, log)
  -- trims + envois de chaque source qui passe par un bus
  for i = 0, reaper.CountTracks(0) - 1 do
    local tr = reaper.GetTrack(0, i)
    local nm = name_of(tr)
    if is_source_track(nm) and M.bus_send(tr) then
      local src = M.src_of(nm)
      local lv = src and levels and levels[src]
      if lv then M.apply_trim(tr, lv, src, stage, send_dest) else M.apply_sends(tr, src, {}, stage) end
    end
  end
  M.ensure_rec_limiter(stage, log, build)
  reaper.PreventUIRefresh(-1)
  return n
end

-- retour à l'ancien câblage pour une paire : chaque send vers son bus redevient un send matériel (même trim)
function M.unwire_pair(pair, log)
  local bus = find_track(M.BUS_PREFIX .. pair)
  local a = tonumber(pair:match("^(%d+)%-")) or 1
  for i = 0, reaper.CountTracks(0) - 1 do
    local tr = reaper.GetTrack(0, i)
    for si = reaper.GetTrackNumSends(tr, 0) - 1, 0, -1 do
      local d = dest_of(tr, si)
      if d and d == bus then
        local vol = reaper.GetTrackSendInfo_Value(tr, 0, si, "D_VOL")
        local mute = reaper.GetTrackSendInfo_Value(tr, 0, si, "B_MUTE")
        local srcchan = reaper.GetTrackSendInfo_Value(tr, 0, si, "I_SRCCHAN")
        local mode = reaper.GetTrackSendInfo_Value(tr, 0, si, "I_SENDMODE")
        reaper.RemoveTrackSend(tr, 0, si)
        if not M.is_stage_name(name_of(tr)) then
          local hw = reaper.CreateTrackSend(tr, nil)
          reaper.SetTrackSendInfo_Value(tr, 1, hw, "I_DSTCHAN", a - 1)
          reaper.SetTrackSendInfo_Value(tr, 1, hw, "I_SENDMODE", mode)
          reaper.SetTrackSendInfo_Value(tr, 1, hw, "I_SRCCHAN", srcchan)
          reaper.SetTrackSendInfo_Value(tr, 1, hw, "D_VOL", vol)
          reaper.SetTrackSendInfo_Value(tr, 1, hw, "B_MUTE", mute)
        end
      end
    end
  end
  for _, nm in ipairs({ M.REV_PREFIX .. pair, M.DLY_PREFIX .. pair, M.BUS_PREFIX .. pair }) do
    local t = find_track(nm)
    if t then reaper.DeleteTrack(t) end
  end
  log("étage de sortie : paire " .. pair .. " retirée — ses sources retournent à la carte")
end

-- ── le tick (golem_watch) : reprendre une piste neuve, publier la mesure du limiteur ──────────────────────────
local tick_state = { raw = nil, stage = nil, next_scan = 0, next_meter = 0 }

local function stray_hw(stage)
  local st = nil
  for i = 0, reaper.CountTracks(0) - 1 do
    local tr = reaper.GetTrack(0, i)
    if reaper.GetTrackNumSends(tr, 1) > 0 then
      local nm = name_of(tr)
      if is_source_track(nm) then
        st = st or stage_tracks(stage)
        for si = 0, reaper.GetTrackNumSends(tr, 1) - 1 do
          local pair = pair_of_dst(reaper.GetTrackSendInfo_Value(tr, 1, si, "I_DSTCHAN"))
          if pair and st[pair] then return true end
        end
      end
    end
  end
  return false
end

function M.tick(root, log)
  local now = reaper.time_precise()
  if now >= tick_state.next_scan then
    tick_state.next_scan = now + 1.0
    local f = io.open(root .. "/presets/.output-stage.json", "r")
    local raw = f and f:read("*a") or nil
    if f then f:close() end
    if raw ~= tick_state.raw then
      tick_state.raw = raw
      local ok, d = pcall(json_decode, raw or "")
      tick_state.stage = (ok and type(d) == "table" and type(d.dests) == "table") and d or nil
    end
    local stage = tick_state.stage
    if stage and stray_hw(stage) then
      log("étage de sortie : une piste sort droit à la carte — reprise")
      M.apply(stage, stage.levels, log)
    end
  end
  if now >= tick_state.next_meter and tick_state.stage then
    tick_state.next_meter = now + 0.25
    M.publish_meter(root, tick_state.stage)
  end
end

-- gmem « golem_bus » (golem_bus.jsfx) -> presets/.bus.json, ~4 fois par seconde. Le gmem attaché avant est rendu :
-- toutes les boucles partagent UN contexte (docs/pitfalls/reaper.md).
local last_beat = {}
function M.publish_meter(root, stage)
  local prev = reaper.gmem_attach("golem_bus")
  local rows = {}
  for idx, d in ipairs(stage.dests or {}) do
    local base = (idx - 1) * 16
    local beat = reaper.gmem_read(base + 4) or 0
    if beat ~= last_beat[idx] then                              -- le JSFX tourne : sa mesure est vivante
      last_beat[idx] = beat
      rows[#rows + 1] = string.format('"%s":{"gr":%.2f,"gr_max":%.2f,"busy":%.4f}', d.pair,
        reaper.gmem_read(base + 1) or 0, reaper.gmem_read(base + 2) or 0, reaper.gmem_read(base + 3) or 0)
    end
  end
  if type(prev) == "string" and prev ~= "" then reaper.gmem_attach(prev) end
  if #rows == 0 then return end
  local path = root .. "/presets/.bus.json"
  local f = io.open(path .. ".tmp", "w")
  if not f then return end
  f:write('{"t":' .. os.time() .. ',"dests":{' .. table.concat(rows, ",") .. '}}')
  f:close()
  os.remove(path)
  os.rename(path .. ".tmp", path)
end

return M
