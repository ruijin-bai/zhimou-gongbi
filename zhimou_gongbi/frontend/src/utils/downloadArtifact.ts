/** ZIP and XLSX both use ZIP containers. Do not save a JSON/HTML error as an archive. */
export async function validateArchiveDownload(blob: Blob): Promise<void> {
  if (!blob.size) throw new Error('下载文件为空，请重试；未生成可用资料包。')
  if (/json|text\/|html/i.test(blob.type)) throw new Error('服务返回了提示内容而非资料文件，请重试或联系管理员。')
  const bytes = new Uint8Array(await blob.slice(0, 4).arrayBuffer())
  if (bytes[0] !== 0x50 || bytes[1] !== 0x4b || !((bytes[2] === 3 && bytes[3] === 4) || (bytes[2] === 5 && bytes[3] === 6))) {
    throw new Error('资料文件格式异常，未保存。请重新下载。')
  }
}
