// index.css가 부르는 파일을 순서대로 이어 붙인 CSS. 주석은 뺀다
import { readFileSync } from "node:fs"

const INDEX = new URL("../src/index.css", import.meta.url)

export function readStyles() {
  return readFileSync(INDEX, "utf8")
    .replace(/@import "([^"]+)";/g, (_, path) => readFileSync(new URL(path, INDEX), "utf8"))
    .replace(/\/\*[\s\S]*?\*\//g, " ")
}
