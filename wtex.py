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
// Original 2048px green WTEX WebP, independent of the in-app wordmark.
const green=Buffer.from([
  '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',
  'OxhVkYBdDPBf7FiRhLOI75+RFRlYgPjYkgpwM0ogX3rwqzxXMMj/e6NXRe/EfFmdX9X+HOYrGvKqPrcwH/vM/RVjtaBvXc2XeS9hoH9PnZdFpKO+nHYvq78f',
  '9T3r/rLEG6iPDXpZzxLYN8/nBWEIg/1rQ1/wW4T7DkS/UHMD7vu76Qsxv+O+4lYvNLyK+1h3gYhaPwd+Y9yJ+C4M+C/1JvIYj/zS/Im8ZiO/i2FE/huRX1Y4',
  'UdBu5MdiicIuQ78mHEXegX79BIpl0H+sGxeP/RZKhX7YL1UqDMZ+u92lS7Hfabk0FfudlUtXYD+mkJ+t5l+wPAv8dfQqBX/JClbNv9Eh6G9uIvpbmFzdv0Xw',
  'bx38O94P/s2Efwur/Vftv2r/Vfuv2n/V/qv2X7X/qv3nv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777//',
  '/vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777//',
  '/vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777//',
  '/vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777//',
  '/vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777//',
  '/vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777//',
  '/vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777//',
  '/vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777//',
  '/vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777//',
  '/vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777//',
  '/vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777///vvvv//++++///7777//',
  '/vuv/qv/6r/6r/6r/+q/+v9/mAD/esK/5Or+fQ3/FuK/DvBPgf7mwr/R8C/ZqxT9ybPAX7z8LPgLgH8K6Qr4twz7nZVLPsd+p+XCYOy3213oh/1SpVw89kuR',
  'UCz2G+5GkXegXzeewi5Dv4ZEAduQnyaayP8H5Hc1nMhrNvI7VpPIfSzyS/Mnog7Ib6k3EbV+DvzGuBNRw6vAr7tARDG/477iVkREIatx399NX/Cdj/sORL8g',
  'DMF9a0NfoJ4lsG+ez0sSb8C+QfTS+vtR37PuLwvfiPpy2r3Mcx7q2xn3MhqrBX3LAl/R5xbo+1jyioSTmK9oCL2ydgbmy+r8Ksm3mO/3Rq+i6SWQLz24AgML',
  'EF/5HKpg0+OI75+RFQnYYQZ8F9pXhL4tA3yZr1Vo/CO8p18rqVC7XLxXOIsq7HMM7xX0rBht1sO9s1GVmFGC9gzb3SrR8T7ae/4JVdIrD+09fKsytF4P9vIC',
  'KzVMi/WMO6nSsUVYTzuucnQW6ykbWWAx1suSWaAd1ltMFpQ/g3odLUFbkd5juUV6I700sqiHEugNsozkJ5xXLLOMMA7n7ZRYhuqUwLzhvIX8t6O8J7FkYfex',
  'KG+rn6W4+Lsgb5jUUhS2DeMVNOMs5j4B422qSZZvnwfxRkmrIHIrwstuQ1UomagFeKtCq4LaX8B3yqFUpaEbjPDuVELV0Ogn6M6Q6ltFTY+hu/vvUxW7L9eB',
  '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',
].join(''),'base64');
async function packageIcons(sharp) {
const icons={};
for(const n of [16,24,32,48,64,128,256,512,1024]) {
  icons[n]=await sharp(green).resize(n,n).ensureAlpha().png().toBuffer();
}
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
// macOS tints menu bar template icons using alpha alone.
const a=await sharp(green).removeAlpha().greyscale().threshold(192).resize(44,44).raw().toBuffer();
const rgba=Buffer.alloc(44*44*4);
a.forEach((v,i)=>rgba[i*4+3]=v);
save('res/mac-tray-dark-x2.png',await sharp(rgba,{raw:{width:44,height:44,channels:4}}).png().toBuffer());
}
async function buildIcons() {
  const path=require('node:path');
  const temp=fs.mkdtempSync(path.join(require('node:os').tmpdir(),'wtex-icons-'));
  try {
    require('node:child_process').execSync('npm install --ignore-scripts --no-audit --no-fund --include=optional sharp@0.34.5',{cwd:temp,stdio:'inherit'});
    await packageIcons(require(path.join(temp,'node_modules','sharp')));
  } finally {
    // Windows can keep loaded native modules locked until Node exits.
    if(process.platform!=='win32') fs.rmSync(temp,{recursive:true,force:true});
  }
}
buildIcons().catch(e=>{ console.error(e); process.exitCode=1; });
""", text=True, check=True)
