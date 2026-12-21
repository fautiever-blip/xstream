import { readFileSync, writeFileSync, mkdirSync, copyFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { dirname, join } from 'node:path'
import sharp from 'sharp'
const resolve = createRequire(import.meta.url).resolve
const names =
  `house squares-four television-simple bookmark user-circle magnifying-glass bell gear caret-down caret-up caret-right caret-left arrow-left arrow-right plus minus x check star info
play pause stop skip-forward skip-back rewind fast-forward speaker-high speaker-slash subtitles picture-in-picture screencast corners-out corners-in list-numbers speedometer repeat shuffle airplay
film-strip film-slate broadcast monitor-play video-camera popcorn ticket clapperboard game-controller music-notes trophy soccer-ball newspaper globe compass heart thumbs-up thumbs-down share-network download-simple clock-counter-clockwise
user users user-plus user-minus identification-card pencil-simple sign-out sign-in baby lock key shield-check fingerprint eye eye-slash envelope password device-mobile desktop devices
credit-card wallet bank receipt currency-dollar calendar-check crown gift tag shopping-bag seal-check chart-line-up lightning fire sliders-horizontal funnel-simple arrows-down-up dots-three trash warning-circle check-circle wifi-slash cloud-slash question lifebuoy chat-text circle-notch cube stack stack-plus`
    .split(/\s+/)
    .filter((n) => n !== 'clapperboard')
const path = (n, w) => resolve('@phosphor-icons/core/assets/' + w + '/' + n + '-' + w + '.svg')
const base = dirname(dirname(dirname(path('house', 'duotone'))))
copyFileSync(join(base, 'LICENSE'), 'public/PHOSPHOR-LICENSE.txt')
const read = (n, w) =>
  readFileSync(path(n, w), 'utf8')
    .split('>')
    .slice(1, -1)
    .join('>')
    .replace(/<\/svg$/, '')
let sprite = ''
for (const name of names) {
  let duo = read(name, 'duotone').replace(
    /opacity="0.2"/g,
    'fill="var(--tone,currentColor)" opacity=".45"',
  )
  let solid = read(name, 'fill')
  for (const [variant, shape] of Object.entries({
    duo,
    solid,
    depth: '<g transform="translate(-6 13)" fill="var(--tone,#8f092e)">' + solid + '</g>' + duo,
  })) {
    const body = '<g fill="currentColor" transform="translate(8 3) scale(.94)">' + shape + '</g>'
    sprite += '<symbol id="' + name + '-' + variant + '" viewBox="0 0 256 256">' + body + '</symbol>'
    mkdirSync('public/icons/' + variant, { recursive: true })
    writeFileSync(
      'public/icons/' + variant + '/' + name + '.svg',
      '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" color="#fbfbfc" style="--tone:#ff204e">' +
        body +
        '</svg>',
    )
  }
}
writeFileSync('public/icons.svg', '<svg xmlns="http://www.w3.org/2000/svg">' + sprite + '</svg>')
writeFileSync('src/icons.json', JSON.stringify(names))
const mark = readFileSync('public/symbol.svg', 'utf8').replace(
  'viewBox',
  'x="28" y="30" width="104" height="100" viewBox',
)
for (const s of [180, 192, 512])
  await sharp(
    Buffer.from(
      '<svg xmlns="http://www.w3.org/2000/svg" width="' +
        s +
        '" height="' +
        s +
        '" viewBox="0 0 160 160"><path fill="#09090b" d="M0 0h160v160H0z"/>' +
        mark +
        '</svg>',
    ),
  )
    .png()
    .toFile('public/app-' + s + '.png')
console.log(names.length, 'icons × 3')
