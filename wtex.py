"""Apply WTEX changes in an isolated Actions checkout. No server data is required."""
from pathlib import Path

def patch(name, old, new):
    path = Path(name)
    source = path.read_text(encoding="utf8")
    if source.count(old) != 1:
        raise RuntimeError(f"Review changed upstream source in {name}")
    path.write_text(source.replace(old, new), encoding="utf8")

cfg = "libs/hbb_common/src/config.rs"
patch(cfg, 'APP_NAME: RwLock<String> = RwLock::new("RustDesk".to_owned())',
      'APP_NAME: RwLock<String> = RwLock::new("WTEXRemoteSupport".to_owned())')

# Ignore cached public hosts while configuration is absent or incomplete.
for suffix, empty in [("", "String::new()"), ("s", "Vec::new()")]:
    signature = f"pub fn get_rendezvous_server{suffix}() -> " + ("Vec<String>" if suffix else "String") + " {"
    patch(cfg, signature, signature + """
        if Self::get_option("custom-rendezvous-server").trim().is_empty()
            || Self::get_option("relay-server").trim().is_empty()
            || Self::get_option("key").trim().is_empty() {
            return """ + empty + """;
        }""")

patch("src/rendezvous_mediator.rs", "pub async fn start_all() {",
      """pub async fn start_all() {
        while Config::get_rendezvous_servers().is_empty() {
            sleep(1.).await;
        }""")

main = "flutter/lib/main.dart"
patch(main, "? const DesktopTabPage()", "? const WtexSetup()")
with open(main, "a", encoding="utf8") as f:
    f.write(r"""

class WtexSetup extends StatefulWidget {
  const WtexSetup({super.key});
  @override
  State<WtexSetup> createState() => _WtexSetupState();
}

class _WtexSetupState extends State<WtexSetup> {
  static const options = ['custom-rendezvous-server', 'relay-server', 'key'];
  final fields = List.generate(3, (_) => TextEditingController());
  bool loading = true, ready = false, saving = false;
  String error = '';

  @override
  void initState() {
    super.initState();
    loadSettings();
  }

  @override
  void dispose() {
    for (final c in fields) {
      c.dispose();
    }
    super.dispose();
  }

  Future<List<String>> readSettings() async {
    final values = <String>[];
    for (final option in options) {
      values.add((await bind.mainGetOption(key: option)).trim());
    }
    return values;
  }

  bool validKey(String key) {
    try {
      return key.length == 44 && base64Decode(key).length == 32;
    } catch (_) {
      return false;
    }
  }

  Future<void> loadSettings() async {
    try {
      final values = await readSettings();
      if (!mounted) return;
      for (int i = 0; i < 3; i++) {
        fields[i].text = values[i];
      }
      ready = values.every((v) => v.isNotEmpty) && validKey(values[2]);
    } catch (_) {
      error = 'Could not read local settings. Restart the app and try again.';
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  Future<void> save() async {
    if (saving) return;
    final values = fields.map((c) => c.text.trim()).toList();
    setState(() { saving = true; error = ''; });
    try {
      if (!validKey(values[2])) {
        error = 'Paste the 32-byte public key from id_ed25519.pub in Base64.';
        return;
      }
      for (final i in [0, 1]) {
        final host = values[i];
        if (host.isEmpty || host.contains(RegExp(r'[\s/@?#]')) ||
            (await bind.mainTestIfValidServer(server: host, testWithProxy: true)).isNotEmpty) {
          error = i == 0 ? 'Check the ID server address.' : 'Check the relay server address.';
          return;
        }
      }
      // Store the ID last, after both the key and relay are present.
      for (final i in [2, 1, 0]) {
        await bind.mainSetOption(key: options[i], value: values[i]);
      }
      final saved = await readSettings();
      ready = [0, 1, 2].every((i) => saved[i] == values[i]);
      if (!ready) error = 'Could not verify the saved settings. Please retry.';
    } catch (_) {
      error = 'Could not configure this device. Check the addresses and retry.';
    } finally {
      if (mounted) setState(() => saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (ready) return const DesktopTabPage();
    if (loading) return const Scaffold(body: Center(child: CircularProgressIndicator()));
    return Scaffold(body: Center(child: SingleChildScrollView(
      padding: const EdgeInsets.all(24),
      child: SizedBox(width: 480, child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          loadLogo(),
          const Text('WTEX Remote Support', style: TextStyle(fontWeight: FontWeight.bold, fontSize: 24)),
          const SizedBox(height: 8),
          const Text('Set up this device. Enter a hostname or IP address with an optional port. Settings are saved locally.'),
          for (int i = 0; i < 3; i++) Padding(
            padding: const EdgeInsets.only(top: 16),
            child: TextField(controller: fields[i], enabled: !saving, autocorrect: false,
              decoration: InputDecoration(border: const OutlineInputBorder(),
                labelText: ['ID server', 'Relay server', 'Server public key'][i]))),
          const SizedBox(height: 10),
          const Text('Use id_ed25519.pub only. Never paste a private key or password.'),
          if (error.isNotEmpty) Text(error, style: TextStyle(color: Theme.of(context).colorScheme.error)),
          const SizedBox(height: 16),
          ElevatedButton(onPressed: saving ? null : save, child: Text(saving ? 'Saving…' : 'Save and continue')),
          TextButton(onPressed: saving ? null : () => windowManager.close(), child: const Text('Close')),
        ],
      )),
    )));
  }
}
""")

# Use a validation-safe service name, with a separate display title.
patch(main, ': bind.mainGetAppNameSync(),', ": 'WTEX Remote Support',")
home = 'flutter/lib/desktop/pages/desktop_home_page.dart'
patch(home, 'child: loadPowered(context),',
      "child: const Text('WTEX Remote Support', style: TextStyle(fontWeight: FontWeight.w600)),")
# Use the built-in footer visibility option on other desktop views.
patch('flutter/lib/common.dart', '''if (bind.mainGetBuildinOption(key: "hide-powered-by-me") == 'Y') {''',
      '''if (bind.isCustomClient() || bind.mainGetBuildinOption(key: "hide-powered-by-me") == 'Y') {''')
rc = 'flutter/windows/runner/Runner.rc'
patch(rc, '"ProductName", "RustDesk"', '"ProductName", "WTEX Remote Support"')
patch(rc, '"RustDesk Remote Desktop"', '"WTEX Remote Support"')
portable = 'libs/portable/Cargo.toml'
patch(portable, 'ProductName = "RustDesk"', 'ProductName = "WTEX Remote Support"')
patch(portable, 'FileDescription = "RustDesk Remote Desktop"', 'FileDescription = "WTEX Remote Support"')
patch('flutter/windows/runner/main.cpp', '  // Uri links dispatch',
      '  app_name = L"WTEX Remote Support";\n  // Uri links dispatch')
patch('flutter/macos/Runner/Info.plist', '<key>CFBundleName</key>\n\t<string>$(PRODUCT_NAME)</string>',
      '<key>CFBundleName</key>\n\t<string>WTEXRemoteSupport</string>\n\t<key>CFBundleDisplayName</key>\n\t<string>WTEX Remote Support</string>')

# Node is provided on both GitHub-hosted desktop runners.
import subprocess
subprocess.run(["node", "-"], input=r"""
// Static cubic paths from the default state of the supplied WTEX SVG, 480 x 210.
const paths = ["M 48 90 C 48 90 48 121 48 133 C 48 159 61 175 83 175 C 104 175 118 158 118 133 C 118 133 118 119 118 110 C 118 136 118 175 152 175 C 175 175 188 157 188 128 C 188 118 188 110 188 110 C 188 152 231 152 231 110 C 231 79 231 47 231 29 C 231 80 231 146 231 153 C 231 183 262 180 278 150 C 264 111 288 91 312 91 C 336 91 350 110 350 130 C 323 130 301 130 278 130 C 278 175 322 187 352 163 C 382 139 408 111 435 88","M 195 65 C 220 65 247 65 270 65","M 370 90 C 390 115 413 151 436 175"];
const zlib = require('node:zlib'), fs = require('node:fs');
const be = n => { const b=Buffer.alloc(4); b.writeUInt32BE(n); return b };
function chunk(tag, data) {
  const body=Buffer.concat([Buffer.from(tag),data]);
  let crc=-1;
  for (const byte of body) {
    crc ^= byte;
    for(let k=0;k<8;k++) crc=(crc>>>1)^((crc&1)?0xedb88320:0);
  }
  return Buffer.concat([be(data.length),body,be((~crc)>>>0)]);
}
// Supersample round strokes and composite against a rounded graphite tile.
function png(w, tile, white=true) {
  const h=tile?w:w*210/480, S=w<=256?4:2, W=w*S,H=h*S;
  const mask=Buffer.alloc(W*H), scale=W/(tile?540:480), radius=12*scale;
  function dot(x,y) {
    x=(x-240)*scale+W/2; y=(y-105)*scale+H/2;
    for(let j=Math.max(0,Math.ceil(y-radius-.5));j<Math.min(H,y+radius);j++){
      const dx=Math.sqrt(Math.max(0,radius**2-(j+.5-y)**2));
      const a=Math.ceil(x-dx-.5),b=Math.floor(x+dx-.5)+1;
      if(a<b) mask.fill(1,j*W+a,j*W+b);
    }
  }
  for(const path of paths) {
    const p=path.match(/\d+/g).map(Number);
    for(let i=2;i<p.length;i+=6) for(let j=0;j<=512;j++) {
      const t=j/512,u=1-t;
      const coord=k=>u**3*p[k-2]+3*t*u*u*p[k]+3*t*t*u*p[k+2]+t**3*p[k+4];
      dot(coord(i),coord(i+1));
    }
  }
  const data=Buffer.alloc((4*w+1)*h);
  for(let y=0;y<h;y++)for(let x=0;x<w;x++){
    let ink=0,alpha=0;
    for(let j=y*S;j<(y+1)*S;j++)for(let i=x*S;i<(x+1)*S;i++){
      const v=mask[j*W+i];ink+=v;
      if(tile) {
        const d=a=>Math.max(0,Math.abs(a+.5-W/2)-W*.28);
        alpha+=Number(d(i)**2+d(j)**2<=(.22*W)**2);
      } else alpha+=v;
    }
    const idx=y*(4*w+1)+4*x+1;
    const c=tile?Math.round(20+235*ink/(S*S)):(white?255:8);
    data.fill(c,idx,idx+3);data[idx+3]=Math.round(255*alpha/(S*S));
  }
  return Buffer.concat([Buffer.from('89504e470d0a1a0a','hex'),
    chunk('IHDR',Buffer.concat([be(w),be(h),Buffer.from([8,6,0,0,0])])),
    chunk('IDAT',zlib.deflateSync(data)),chunk('IEND',Buffer.alloc(0))]);
}
const save=(p,b)=>{fs.mkdirSync(require('path').dirname(p),{recursive:true});fs.writeFileSync(p,b)};
const icons={};
for(const n of [16,24,32,48,64,128,256,512,1024]) icons[n]=png(n,true);
for(const name of ['logo','logo_light','logo_dark']) save('flutter/assets/'+name+'.png',png(960,false,name==='logo_dark'));
for(const name of ['flutter/assets/icon.png','res/icon.png','res/mac-icon.png']) save(name,icons[512]);
const sizes=[16,24,32,48,64,128,256],header=Buffer.alloc(6+16*sizes.length);
header[2]=1;header[4]=sizes.length;
let offset=header.length;
sizes.forEach((s,i)=>{
  const k=6+16*i;header[k]=header[k+1]=s%256;header[k+4]=1;header[k+6]=32;
  header.writeUInt32LE(icons[s].length,k+8);header.writeUInt32LE(offset,k+12);offset+=icons[s].length;
});
const ico=Buffer.concat([header,...sizes.map(s=>icons[s])]);
for(const name of ['res/icon.ico','res/tray-icon.ico','flutter/windows/runner/resources/app_icon.ico'])save(name,ico);
const chunks=Object.entries({icp4:16,icp5:32,icp6:64,ic07:128,ic08:256,ic09:512,ic10:1024})
  .map(([tag,n])=>Buffer.concat([Buffer.from(tag),be(8+icons[n].length),icons[n]]));
const body=Buffer.concat(chunks);
save('flutter/macos/Runner/AppIcon.icns',Buffer.concat([Buffer.from('icns'),be(8+body.length),body]));
save('res/mac-tray-dark-x2.png',png(96,false,false));
""", text=True, check=True)
