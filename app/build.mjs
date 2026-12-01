// Builds the phone app into dist/: the app shell (www/) plus the real touch UI from firmware/ui/, with the
// UI's absolute URLs made relative and a small shim added so its /api calls go over Bluetooth.
//
//   node build.mjs            -> dist/
//
// The UI is copied, never forked: a change in firmware/ui reaches the phone app on the next build.
import { cpSync, mkdirSync, readFileSync, rmSync, writeFileSync, existsSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const ui = resolve(here, "../firmware/ui"), dist = join(here, "dist");

rmSync(dist, { recursive: true, force: true });
cpSync(join(here, "www"), dist, { recursive: true });
mkdirSync(join(dist, "ui"), { recursive: true });
for (const f of ["app.js", "style.css"]) cpSync(join(ui, f), join(dist, "ui", f));

const must = (text, from, to) => {
  if (!text.includes(from)) throw new Error(`build: expected to find ${JSON.stringify(from)} in firmware/ui/index.html; has the UI changed?`);
  return text.replace(from, to);
};
let html = readFileSync(join(ui, "index.html"), "utf8");
html = must(html, 'href="/ui/style.css"', 'href="style.css"');
html = must(html, 'src="/ui/app.js"', 'src="app.js"');
html = must(html, "<title>NetScope X1</title>", "<title>NetScope</title>");
html = must(html, '<link rel="icon"', '<script src="../ui-shim.js"></script>\n<link rel="icon"');
writeFileSync(join(dist, "ui", "index.html"), html);

const js = readFileSync(join(dist, "ui", "app.js"), "utf8");
if (/['"`]\/ui\//.test(js)) throw new Error("build: firmware/ui/app.js refers to /ui/ directly; make it relative first");

// the optional native transport bundle (Capacitor): only when its dependencies are installed
const native = join(here, "node_modules", "@capacitor-community", "bluetooth-le");
if (process.argv.includes("--native")) {
  if (!existsSync(native)) throw new Error("build --native: run `npm install` in app/ first");
  const { build } = await import("esbuild");
  await build({ entryPoints: [join(here, "native/capacitor-entry.js")], bundle: true, format: "esm", target: "es2020",
    outfile: join(dist, "transports/capacitor.bundle.js"), logLevel: "warning" });
}
console.log(`built ${dist}`);
