// usage: gjs dispcfg.js state | gjs dispcfg.js apply '<json logical monitors>' [method]
const {Gio, GLib} = imports.gi;
const bus = Gio.DBus.session;
function call(m, args, sig) {
  return bus.call_sync('org.gnome.Mutter.DisplayConfig', '/org/gnome/Mutter/DisplayConfig',
    'org.gnome.Mutter.DisplayConfig', m, args, sig ? new GLib.VariantType(sig) : null,
    Gio.DBusCallFlags.NONE, 20000, null).recursiveUnpack();
}
const [serial, monitors, logical] = call('GetCurrentState', null, null);
const cmd = ARGV[0] || 'state';
if (cmd === 'state') {
  print('serial ' + serial);
  for (const [spec, modes] of monitors) {
    const conn = spec[0];
    const cur = modes.filter(m => m[6]['is-current']).map(m => m[0]);
    print(conn + ' ' + spec[1] + ' ' + spec[2] + ' current=' + cur + ' modes=' + modes.slice(0, 8).map(m => m[0]).join(','));
  }
  for (const [x, y, scale, transform, primary, mons] of logical)
    print('logical ' + x + ',' + y + ' scale=' + scale + ' transform=' + transform + ' primary=' + primary + ' ' + mons.map(s => s[0]).join('+'));
} else {
  // apply: JSON [[x,y,scale,transform,primary,[[connector,modeId]]], ...]
  const lms = JSON.parse(ARGV[1]).map(([x, y, s, t, p, ms]) =>
    [x, y, s, t, p, ms.map(([c, id]) => [c, id, {}])]);
  const method = parseInt(ARGV[2] || '1');
  const v = new GLib.Variant('(uua(iiduba(ssa{sv}))a{sv})', [serial, method, lms, {}]);
  try { call('ApplyMonitorsConfig', v, null); print('applied'); } catch (e) { print('ERROR ' + e.message); }
}
