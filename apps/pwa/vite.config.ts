import { defineConfig, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'
import { createHash } from 'node:crypto'
import { readFileSync, readdirSync } from 'node:fs'
const backend = process.env.XSTREAM_PROXY || 'http://127.0.0.1:8081'
const legacyProxy = Object.fromEntries(
  ['/api/vod','/api/catalog/','/api/health'].map((k) => [k, { target: backend, changeOrigin: true }]),
)
const proxy = {
  '/hls_h264/': { target: process.env.XSTREAM_V1_PROXY || 'http://127.0.0.1:8090', changeOrigin: true },
  '/api/v1/': { target: process.env.XSTREAM_V1_PROXY || 'http://127.0.0.1:8090', changeOrigin: true },
  ...legacyProxy,
}
const pwa: Plugin = {
  name: 'xstream-offline',
  apply: 'build',
  enforce: 'post',
  generateBundle(_, bundle) {
    const template = readFileSync('scripts/sw.js', 'utf8')
    const hash = createHash('sha256').update(template)
    const files: string[] = []
    for (const file of Object.values(bundle)) {
      if (file.fileName.endsWith('.map')) continue
      if (!/^assets\/hls-/.test(file.fileName)) files.push('/' + file.fileName)
      hash.update(file.fileName).update(file.type === 'chunk' ? file.code : file.source)
    }
    for (const file of readdirSync('public', { recursive: true, encoding: 'utf8' })) {
      if (!/\.(svg|webmanifest|webp|png)$/.test(file) || /^icons[\\/]/.test(file)) continue
      if (!/^art[\\/]/.test(file) || /^art[\\/]wide0\.webp$/.test(file)) files.push('/' + file.replaceAll('\\', '/'))
      hash.update(file).update(readFileSync('public/' + file))
    }
    this.emitFile({
      type: 'asset',
      fileName: 'sw.js',
      source: template
        .replace('__VERSION__', hash.digest('hex').slice(0, 16))
        .replace('__ASSETS__', JSON.stringify(files)),
    })
  },
}
export default defineConfig({
  server: { proxy },
  preview: { proxy },
  plugins: [react(), pwa],
})
