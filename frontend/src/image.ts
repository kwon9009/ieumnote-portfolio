// 그림 사진 줄이기 (F18-d, 결정 90): 휴대폰 · 태블릿 사진(3~6MB)을 긴 변 1600px JPEG로 바꿔 올린다 — 올리는 시간과 저장 크기(표 안, 암호)를 줄이고,
// 그리면서 사진의 위치 · 기기 정보(EXIF)도 떨어진다. 돌아간 사진은 브라우저가 EXIF 방향대로 세워 준다(imageOrientation: from-image).
export const MAX_SIDE = 1600
const QUALITY = 0.85
// 직인 그림 (F25-q, 결정 157): 둘레의 빈 곳을 잘라 내고 긴 변 600px PNG로 바꿔 올린다. 종이에는 한 변 2.4cm로 찍히므로 600px이면 600dpi가 넘는다.
// PNG로 두는 까닭: 투명한 배경이 그대로 남고, 붉은 선의 가장자리가 JPEG처럼 번지지 않는다
export const SEAL_SIDE = 600
const SEAL_READ_SIDE = 1200 // 잘라 내기 전에 읽는 크기. 둘레를 잘라 낸 뒤에도 600px이 남게 넉넉히 읽는다

// 파일을 읽어 긴 변이 maxSide를 넘지 않게 다시 그린다. paper를 주면 그 색을 먼저 칠한다(투명한 배경을 종이 색으로). 주지 않으면 투명한 배경이 남는다.
// unreadable은 그림 파일이 아니거나 깨져 읽지 못했을 때의 문구다
async function redraw(file: File, maxSide: number, paper: string | null, unreadable: string): Promise<HTMLCanvasElement> {
  let bitmap: ImageBitmap
  try {
    bitmap = await createImageBitmap(file, { imageOrientation: "from-image" })
  } catch {
    throw new Error(unreadable)
  }
  const scale = Math.min(1, maxSide / Math.max(bitmap.width, bitmap.height))
  const width = Math.max(1, Math.round(bitmap.width * scale))
  const height = Math.max(1, Math.round(bitmap.height * scale))
  const canvas = document.createElement("canvas")
  canvas.width = width
  canvas.height = height
  const context = canvas.getContext("2d")
  if (!context) {
    bitmap.close()
    throw new Error("이 브라우저에서는 그림을 줄일 수 없습니다.")
  }
  if (paper !== null) {
    context.fillStyle = paper
    context.fillRect(0, 0, width, height)
  }
  context.imageSmoothingQuality = "high" // 크게 줄일 때 가는 선이 끊기지 않게
  context.drawImage(bitmap, 0, 0, width, height)
  bitmap.close()
  return canvas
}

// 찍은 검사지 사진 (F8): 4MB가 넘을 때만 긴 변 2400px JPEG로 바꿔 올린다. 서버도 2400px까지만 읽으므로(services/paper.py의 MAX_SIDE) 읽기에는 차이가 없고,
// 한 번에 4.5MB까지만 받는 서버(체험판이 도는 Vercel 함수)에도 휴대폰 사진을 올릴 수 있다. 브라우저가 열지 못하는 파일은 그대로 보낸다(까닭은 서버가 알려 준다)
const SHEET_SIDE = 2400
const SHEET_BYTES = 4 * 1024 * 1024

export async function fitSheetPhoto(file: File): Promise<Blob> {
  if (file.size <= SHEET_BYTES) {
    return file
  }
  try {
    const canvas = await redraw(file, SHEET_SIDE, "#fff", "")
    return (await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.9))) ?? file
  } catch {
    return file
  }
}

export async function shrinkImage(file: File): Promise<Blob> {
  const canvas = await redraw(file, MAX_SIDE, "#fff", "이미지 파일을 읽을 수 없습니다. JPG, PNG, WEBP 사진을 골라 주세요.") // PNG의 투명 배경은 흰 종이로
  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/jpeg", QUALITY))
  if (!blob) {
    throw new Error("그림을 줄이지 못했습니다. 다른 사진으로 해 보세요.")
  }
  return blob
}

// 직인이 그려진 곳을 감싸는 네모(둘레의 빈 곳을 뺀 자리). 직인 그림의 칸은 종이에서 한 변 2.4cm라(「국립 각급 학교 관인규칙」 제2조와 별표),
// 둘레에 여백이 있는 그림을 그대로 넣으면 직인이 규격보다 작게 찍힌다. 그래서 직인의 바깥 선이 그림의 가장자리가 되게 잘라 낸다.
// 빈 곳으로 보는 점: 거의 투명하거나(알파 16 이하) 거의 흰색(세 값 모두 245 이상). 바탕이 흰색이 아닌 스캔 그림은 잘리지 않고 그대로 남는다. 온통 빈 그림이면 null
function inkBox(context: CanvasRenderingContext2D, width: number, height: number): { x: number; y: number; width: number; height: number } | null {
  const { data } = context.getImageData(0, 0, width, height)
  let left = width
  let top = height
  let right = -1
  let bottom = -1
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const at = (y * width + x) * 4
      if (data[at + 3] <= 16 || (data[at] >= 245 && data[at + 1] >= 245 && data[at + 2] >= 245)) continue
      if (x < left) left = x
      if (x > right) right = x
      if (y < top) top = y
      if (y > bottom) bottom = y
    }
  }
  return right < left ? null : { x: left, y: top, width: right - left + 1, height: bottom - top + 1 }
}

export async function shrinkSeal(file: File): Promise<Blob> {
  const read = await redraw(file, SEAL_READ_SIDE, null, "그림 파일을 읽을 수 없습니다. PNG, JPG, WEBP 파일을 골라 주세요.")
  const ink = read.getContext("2d")
  const box = (ink && inkBox(ink, read.width, read.height)) ?? { x: 0, y: 0, width: read.width, height: read.height }
  const scale = Math.min(1, SEAL_SIDE / Math.max(box.width, box.height))
  const canvas = document.createElement("canvas")
  canvas.width = Math.max(1, Math.round(box.width * scale))
  canvas.height = Math.max(1, Math.round(box.height * scale))
  canvas.getContext("2d")?.drawImage(read, box.x, box.y, box.width, box.height, 0, 0, canvas.width, canvas.height)
  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/png"))
  if (!blob) {
    throw new Error("그림을 줄이지 못했습니다. 다른 파일로 해 보세요.")
  }
  return blob
}
