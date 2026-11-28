-- List the PH-1 card's PipeWire profiles and routes (ports).
-- [phone] runuser -u ankur -- env XDG_RUNTIME_DIR=/run/user/1000 timeout 10 wpexec wp-routes.lua
local pending = 0
local function done() pending = pending - 1; if pending == 0 then Core.quit() end end
local function dump(dev, id)
  pending = pending + 1
  dev:enum_params(id, function(it, err)
    if err then print(id, "error", err) done() return end
    for p in it:iterate() do
      local t = p:parse().properties
      local devs = ""
      if t.devices then for _, d in ipairs(t.devices) do devs = devs .. d .. "," end end
      print(string.format("%-11s idx=%s name=%s dir=%s prio=%s avail=%s devices=%s profiles=%s",
        id, tostring(t.index), tostring(t.name), tostring(t.direction), tostring(t.priority),
        tostring(t.available), devs, t.profiles and #t.profiles or "-"))
    end
    done()
  end)
end
local om = ObjectManager { Interest { type = "device", Constraint { "device.name", "matches", "alsa_card.platform-sound" } } }
om:connect("object-added", function(_, dev)
  for _, id in ipairs({ "EnumProfile", "Profile", "EnumRoute", "Route" }) do dump(dev, id) end
end)
om:activate()
