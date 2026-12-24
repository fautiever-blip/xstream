import snapshot from './selection.json'
import type { Art, Item, Channel } from './api'
export type { Art, Item, Channel, Session, PlayResult, VodList, VodDetail, LiveList, Status, Health, Genre, Actor, GenreList, ActorList, SimilarList } from './api'
export {
  base,
  api,
  getVod,
  getVodDetail,
  playSession,
  preloadMedia,
  preloadDetailsChunk,
  getLive,
  getStatus,
  getHealth,
  getGenres,
  getActors,
  getSimilar,
  preconnect,
} from './api'
export type Settings = {
  name: string
  avatar: number
  quality: string
  language: string
  subs: boolean
  watched: boolean
}
export type Progress = { item: Item; episode: number; time: number; duration: number; updated: number }
export const defaults: Settings = {
  name: 'Mi perfil',
  avatar: 0,
  quality: '720',
  language: 'es',
  subs: false,
  watched: false,
}
const synopsis = [
  'Paul Atreides se une a Chani y a los Fremen en un viaje de venganza contra los conspiradores que destruyeron a su familia.',
  'Un asesino deja pistas para Batman en cada escena de un crimen. La investigación amenaza con sacar a la luz los secretos de Gotham y de su propia familia.',
  'Con la Tierra al borde del colapso, un piloto atraviesa un agujero de gusano en busca de un nuevo hogar para la humanidad.',
  'Wade Wilson recluta a un Wolverine de otra realidad para salvar a los suyos, aunque primero tendrán que aprender a soportarse.',
  'En un país devastado por una infección, Joel recibe el encargo de sacar a Ellie de una zona de cuarentena. Juntos emprenden un viaje que cambiará sus vidas.',
  'El físico J. Robert Oppenheimer dirige el proyecto de Los Álamos y se enfrenta a las consecuencias de su creación.',
  'Una decisión sobre la sucesión del Trono de Hierro divide a la familia Targaryen y pone en peligro el futuro de los Siete Reinos.',
  'Un grupo de jóvenes explora una estación espacial abandonada en busca de una salida de su colonia. Algo sigue vivo a bordo.',
  'Tras la caída de su hogar, Lucio entra en el Coliseo mientras dos emperadores gobiernan Roma con mano de hierro.',
  'El agente K descubre un secreto capaz de alterar el frágil equilibrio entre humanos y replicantes.',
  'John busca la forma de derrotar a la Alta Mesa. Su última oportunidad de escapar pasa por un duelo en París.',
  'Miles Morales cruza el multiverso y descubre que los demás Spider-Man tienen una idea muy distinta de lo que significa salvar a alguien.',
  'Arrancada del Lugar Verde, Furiosa busca el camino de regreso en medio de una guerra por el control del páramo.',
  'Arthur Fleck sueña con hacer reír a Gotham mientras la ciudad se hunde en una espiral de violencia.',
  'La desaparición de Will Byers lleva a sus amigos a una niña con poderes y a un laboratorio que oculta una puerta a otro mundo.',
  'Carmy deja la alta cocina para hacerse cargo de la tienda de sándwiches de su familia en Chicago.',
  'Un profesor de química enfermo se asocia con un antiguo alumno para asegurar el futuro económico de su familia.',
  'Los empleados de Lumon dividen quirúrgicamente sus recuerdos laborales y personales. Mark empieza a dudar del acuerdo.',
  'Dos hermanas de Zaun quedan en lados opuestos de un conflicto que cambiará el destino de Piltover.',
  'Tras la explosión del reactor cuatro, científicos y bomberos arriesgan la vida para contener el desastre.',
  'Una habitante de un refugio sale a la superficie en busca de su padre y descubre las reglas del yermo.',
  'En una sociedad que vive bajo tierra, una ingeniera investiga una muerte que pone en duda la historia del silo.',
  'La desaparición de un niño revela una conexión entre cuatro familias de Winden a través de varias generaciones.',
  'Oz Cobb aprovecha el vacío de poder en Gotham para disputar el control de sus calles.',
  'Cientos de personas endeudadas aceptan competir en juegos infantiles. El coste de perder se revela en la primera ronda.',
  'Cobb sabe extraer secretos de los sueños. Para volver a casa tendrá que hacer lo contrario e implantar una idea.',
  'Una lingüista intenta descifrar el lenguaje de unos visitantes antes de que el miedo provoque una guerra.',
  'Maverick regresa a Top Gun para preparar a un grupo de pilotos para una misión casi imposible.',
  'La familia Sully busca refugio en los arrecifes de Pandora y aprende a vivir junto al clan Metkayina.',
  'Al descubrir que le queda una sola vida, el Gato con Botas parte en busca de una estrella mágica.',
  'Una robot naufraga en una isla y aprende a cuidar de un pequeño ganso huérfano.',
  'Una estrella de la televisión prueba un tratamiento que promete crear una versión más joven de sí misma.',
  'Una joven recién casada siente la presencia de un conde que viaja desde Transilvania para reclamarla.',
  'Una boda en Las Vegas enfrenta a Ani, una joven de Brooklyn, con la poderosa familia de su marido.',
  'Una crisis inesperada lleva a Barbie y Ken fuera de Barbieland y al mundo real.',
  'Cuando el agua cubre su hogar, un gato comparte un velero con varios animales que apenas conoce.',
  'Un cardenal preside la elección de un nuevo papa y descubre secretos que pueden cambiar la votación.',
  'Antes de que Oz las convirtiera en rivales, Elphaba y Glinda compartieron habitación y una amistad improbable.',
  'Un trabajador reemplazable de una colonia espacial vuelve de una misión y descubre que ya han impreso a su sucesor.',
  'Un grupo de agentes enviados a una trampa tendrá que colaborar para enfrentarse a su pasado.',
  'Dos hermanos regresan a Misisipi para abrir un club de blues. Una presencia sobrenatural llega la noche de la inauguración.',
  'Clark Kent debe defender sus principios cuando una intervención en el extranjero pone al mundo en su contra.',
  'Cuatro desconocidos atraviesan un portal y aprenden a construir para sobrevivir en un mundo de bloques.',
  'Una pesadilla recurrente empuja a Stefani a investigar el accidente que su abuela evitó décadas atrás.',
  'Hipo rompe con la tradición de su aldea vikinga al hacerse amigo de un dragón herido.',
  'La casa Atreides recibe el control de Arrakis, el único planeta que produce la especia que hace posible el viaje interestelar.',
  'Dos hermanas Harkonnen luchan por asegurar el futuro de la orden que dará origen a las Bene Gesserit.',
]
const lengths = [166, 176, 169, 128, 0, 180, 0, 119, 148, 164, 169, 140, 148, 122]
export const selection: Item[] = snapshot.map((v, i) => ({
  ...v,
  description: synopsis[i],
  duration: lengths[i] ? Math.floor(lengths[i] / 60) + ' h ' + (lengths[i] % 60) + ' min' : v.duration,
}))
export const byId = new Map(selection.map((v) => [v.contentId, v]))
export const series = (v: Item) => v.programType === 'teleplay'
export const episodes = (v: Item) => Math.max(1, Number(v.updateCount || v.volumnCount) || 1)
export const title = (v: Item) => (v.art === 4 ? 'The Last of Us T1' : v.name.trim())
const translations: Record<string, string> = {
  Action: 'Acción',
  Adventure: 'Aventura',
  Animation: 'Animación',
  Biography: 'Biografía',
  Comedy: 'Comedia',
  Crime: 'Crimen',
  Documentary: 'Documental',
  Drama: 'Drama',
  Family: 'Familiar',
  Fantasy: 'Fantasía',
  History: 'Historia',
  Horror: 'Terror',
  Music: 'Música',
  Mystery: 'Misterio',
  Romance: 'Romance',
  'Sci-Fi': 'Ciencia ficción',
  Thriller: 'Suspenso',
  War: 'Bélica',
  Western: 'Western',
  Sport: 'Deporte',
}
export const genres = Object.values(translations)
export const genreLabel = (name: string) => translations[name] || name
export const tags = (v: Item) =>
  (v.tags || '')
    .split(',')
    .map((t) => t.trim())
    .filter(Boolean)
    .map((t) => translations[t] || t)
export const normalize = (s: string) =>
  s
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
export function enrich(v: Item): Item {
  const local = byId.get(v.contentId)
  return local
    ? {
        ...v,
        art: local.art,
        posterList: v.posterList?.length
          ? v.posterList.map(({ fileType, fileUrl }) => ({
              fileType,
              fileUrl,
              cached: local.posterList?.find((p) => p.fileUrl === fileUrl)?.cached,
            }))
          : local.posterList,
        description: v.description || local.description,
        duration: v.duration || local.duration,
      }
    : v
}
