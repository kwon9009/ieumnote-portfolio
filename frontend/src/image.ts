// 그림 사진은 긴 변 1600px의 JPEG로 줄여 올린다. 다시 그리면서 위치 정보(EXIF)도 지워진다
export const MAX_SIDE = 1600
const QUALITY = 0.85
// 직인은 둘레의 빈 곳을 잘라 내고 긴 변 600px의 PNG로 올린다(투명한 배경을 유지한다)
export const SEAL_SIDE = 600
const SEAL_READ_SIDE = 1200 // 둘레를 잘라 낸 뒤에도 600px이 남도록 크게 읽는다

// paper를 주면 투명한 배경을 그 색으로 칠한다
async function redraw(
  file: File,
  maxSide: number,
  paper: string | null,
  unreadable: string,
): Promise<HTMLCanvasElement> {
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
  context.imageSmoothingQuality = "high"
  context.drawImage(bitmap, 0, 0, width, height)
  bitmap.close()
  return canvas
}

// 검사지 사진은 4MB가 넘을 때만 줄인다. 서버도 2400px까지만 읽고, Vercel 함수는 요청을 4.5MB까지만 받는다
const SHEET_SIDE = 2400
const SHEET_BYTES = 4 * 1024 * 1024

export async function fitSheetPhoto(file: File): Promise<Blob> {
  if (file.size <= SHEET_BYTES) {
    return file
  }
  try {
    const canvas = await redraw(file, SHEET_SIDE, "#fff", "")
    return (
      (await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.9))) ??
      file
    )
  } catch {
    return file
  }
}

export async function shrinkImage(file: File): Promise<Blob> {
  const canvas = await redraw(
    file,
    MAX_SIDE,
    "#fff",
    "이미지 파일을 읽을 수 없습니다. JPG, PNG, WEBP 사진을 골라 주세요.",
  )
  const blob = await new Promise<Blob | null>((resolve) =>
    canvas.toBlob(resolve, "image/jpeg", QUALITY),
  )
  if (!blob) {
    throw new Error("그림을 줄이지 못했습니다. 다른 사진으로 해 보세요.")
  }
  return blob
}

// 직인이 그려진 영역. 여백이 있으면 규격(한 변 2.4cm)보다 작게 찍힌다
function inkBox(
  context: CanvasRenderingContext2D,
  width: number,
  height: number,
): { x: number; y: number; width: number; height: number } | null {
  const { data } = context.getImageData(0, 0, width, height)
  let left = width
  let top = height
  let right = -1
  let bottom = -1
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const at = (y * width + x) * 4
      if (data[at + 3] <= 16 || (data[at] >= 245 && data[at + 1] >= 245 && data[at + 2] >= 245))
        continue
      if (x < left) left = x
      if (x > right) right = x
      if (y < top) top = y
      if (y > bottom) bottom = y
    }
  }
  return right < left
    ? null
    : { x: left, y: top, width: right - left + 1, height: bottom - top + 1 }
}

export async function shrinkSeal(file: File): Promise<Blob> {
  const read = await redraw(
    file,
    SEAL_READ_SIDE,
    null,
    "그림 파일을 읽을 수 없습니다. PNG, JPG, WEBP 파일을 골라 주세요.",
  )
  const ink = read.getContext("2d")
  const box = (ink && inkBox(ink, read.width, read.height)) ?? {
    x: 0,
    y: 0,
    width: read.width,
    height: read.height,
  }
  const scale = Math.min(1, SEAL_SIDE / Math.max(box.width, box.height))
  const canvas = document.createElement("canvas")
  canvas.width = Math.max(1, Math.round(box.width * scale))
  canvas.height = Math.max(1, Math.round(box.height * scale))
  canvas
    .getContext("2d")
    ?.drawImage(read, box.x, box.y, box.width, box.height, 0, 0, canvas.width, canvas.height)
  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/png"))
  if (!blob) {
    throw new Error("그림을 줄이지 못했습니다. 다른 파일로 해 보세요.")
  }
  return blob
}
