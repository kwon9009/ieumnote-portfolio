// 그림 사진 줄이기 (F18-d, 결정 90): 휴대폰 · 태블릿 사진(3~6MB)을 긴 변 1600px JPEG로 바꿔 올린다 — 올리는 시간과 저장 크기(표 안, 암호)를 줄이고,
// 그리면서 사진의 위치 · 기기 정보(EXIF)도 떨어진다. 돌아간 사진은 브라우저가 EXIF 방향대로 세워 준다(imageOrientation: from-image).
export const MAX_SIDE = 1600
const QUALITY = 0.85

export async function shrinkImage(file: File): Promise<Blob> {
  let bitmap: ImageBitmap
  try {
    bitmap = await createImageBitmap(file, { imageOrientation: "from-image" })
  } catch {
    throw new Error("이미지 파일을 읽을 수 없습니다. JPG · PNG · WEBP 사진을 골라 주세요.")
  }
  const scale = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height))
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
  context.fillStyle = "#fff" // PNG의 투명 배경은 흰 종이로
  context.fillRect(0, 0, width, height)
  context.drawImage(bitmap, 0, 0, width, height)
  bitmap.close()
  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/jpeg", QUALITY))
  if (!blob) {
    throw new Error("그림을 줄이지 못했습니다. 다른 사진으로 해 보세요.")
  }
  return blob
}
