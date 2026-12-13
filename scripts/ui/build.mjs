import { build } from "esbuild";
import { copyFile, mkdir } from "node:fs/promises";

const output = "../../motion/static/vendor/";
await mkdir(output, {recursive: true});
await build({
  entryPoints: ["components.js"], outfile: output + "ui.js",
  bundle: true, minify: true, format: "esm", legalComments: "none",
});
const inter = "@fontsource-variable/inter";
for (const [source, title] of [["three", "Three"], ["lucide", "Lucide"], [inter, "Inter"]]) {
  await copyFile("node_modules/" + source + "/LICENSE", output + title + "-LICENSE.txt");
}
for (const subset of ["latin", "latin-ext"]) {
  const file = "inter-" + subset + "-wght-normal.woff2";
  await copyFile("node_modules/" + inter + "/files/" + file, output + file);
}
