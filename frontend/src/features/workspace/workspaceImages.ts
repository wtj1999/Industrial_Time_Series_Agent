import { readWorkspaceFile, type WorkspaceFile, type WorkspaceRun } from './api';

interface ImageFormat {
  mime: string;
  matches: (bytes: Uint8Array) => boolean;
}

function hasBytes(bytes: Uint8Array, signature: number[], offset = 0) {
  return signature.every((value, index) => bytes[offset + index] === value);
}

const jpeg = { mime: 'image/jpeg', matches: (bytes: Uint8Array) => hasBytes(bytes, [0xff, 0xd8, 0xff]) };
const formats = new Map<string, ImageFormat>([
  ['png', { mime: 'image/png', matches: bytes => hasBytes(bytes, [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]) }],
  ['jpg', jpeg],
  ['jpeg', jpeg],
  ['webp', { mime: 'image/webp', matches: bytes => hasBytes(bytes, [0x52, 0x49, 0x46, 0x46]) && hasBytes(bytes, [0x57, 0x45, 0x42, 0x50], 8) }],
  ['gif', { mime: 'image/gif', matches: bytes => hasBytes(bytes, [0x47, 0x49, 0x46, 0x38]) && (bytes[4] === 0x37 || bytes[4] === 0x39) && bytes[5] === 0x61 }],
]);

function imageFormat(path: string) {
  const extension = /\.([a-z0-9]+)$/i.exec(path)?.[1];
  return extension && formats.get(extension.toLowerCase());
}

export const isWorkspaceImage = (path: string) => Boolean(imageFormat(path));

export async function readWorkspaceImage(id: string, path: string, signal: AbortSignal) {
  const format = imageFormat(path);
  if (!format) throw new Error('此图片格式暂不支持预览');
  const file = await readWorkspaceFile(id, path, signal);
  const header = new Uint8Array(await file.slice(0, 12).arrayBuffer());
  if (!format.matches(header)) throw new Error('无法预览这张图片，可下载查看原文件');
  return file.slice(0, file.size, format.mime);
}

export function referencedImages(runs: WorkspaceRun[], files: WorkspaceFile[]) {
  const finished = runs.filter(run => run.status === 'completed' || run.status === 'partial').reverse();
  // With only one run in the space, saved outputs can be shown even if its reply was lost.
  const onlyRun = runs.length === 1 && runs[0].status === 'partial' ? runs[0] : undefined;
  const images = new Map<string, string[]>();
  // File paths point to the current snapshot, so show each image under its latest mention.
  for (const { path } of files) {
    if (!isWorkspaceImage(path)) continue;
    const encodedPath = path.split('/').map(encodeURIComponent).join('/');
    const run = finished.find(({ answer }) => answer.includes(path) || answer.includes(encodedPath))
      ?? (path.startsWith('outputs/') ? onlyRun : undefined);
    if (run) {
      const paths = images.get(run.id) ?? [];
      paths.push(path);
      images.set(run.id, paths);
    }
  }
  return images;
}
