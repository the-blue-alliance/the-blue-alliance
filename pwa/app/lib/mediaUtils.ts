import { Media } from '~/api/tba/read';

/** Media types that represent displayable images. */
export const IMAGE_MEDIA_TYPES: ReadonlySet<Media['type']> = new Set([
  'imgur',
  'cdphotothread',
  'cd-thread',
  'external-link',
]);

const EMBED_MEDIA_TYPE_LIST = [
  'imgur',
  'instagram-image',
  'cd-thread',
  'grabcad',
  'onshape',
] as const;

/** Media types that represent embeddable images (shown in the media gallery). */
export const EMBED_MEDIA_TYPES: ReadonlySet<Media['type']> = new Set(
  EMBED_MEDIA_TYPE_LIST,
);

/** A media item of one of the embeddable types in `EMBED_MEDIA_TYPES`. */
export type EmbedMedia = Media & {
  type: (typeof EMBED_MEDIA_TYPE_LIST)[number];
};

function isEmbedMedia(media: Media): media is EmbedMedia {
  return EMBED_MEDIA_TYPES.has(media.type);
}

/** Media types that represent CAD models. */
export const CAD_MEDIA_TYPES: ReadonlySet<Media['type']> = new Set([
  'grabcad',
  'onshape',
]);

/** Returns the image URL for a media item, handling type-specific URL formats. */
export function getMediaImageUrl(media: Media): string | undefined {
  if (media.type === 'cd-thread') {
    return media.details?.image_url ?? undefined;
  }
  return media.direct_url || undefined;
}

function imgurThumbUrl(
  directUrl: string | undefined,
  size: 'm' | 'l' | 'h',
): string | undefined {
  if (!directUrl) return undefined;
  let parsed: URL;
  try {
    parsed = new URL(directUrl);
  } catch {
    return undefined;
  }
  if (parsed.hostname !== 'i.imgur.com') return undefined;
  const match = parsed.pathname.match(
    /^\/([A-Za-z0-9]+)\.(jpe?g|png|gif|webp)$/i,
  );
  if (!match) return undefined;
  const [, id, ext] = match;
  if (id.length === 8 && /[sbtmlh]$/.test(id)) return undefined;
  return `https://i.imgur.com/${id}${size}.${ext}`;
}

/** Returns an appropriately sized thumbnail URL for a media item, falling back to the full-resolution URL when the provider has no resized variant. */
export function getMediaThumbUrl(media: Media): string | undefined {
  if (media.type === 'imgur') {
    return imgurThumbUrl(media.direct_url, 'l') ?? getMediaImageUrl(media);
  }
  if (media.type === 'smugmug-photo') {
    return media.details?.image_url_med ?? getMediaImageUrl(media);
  }
  if (media.type === 'smugmug-album') {
    return media.details?.cover_url_med ?? getMediaImageUrl(media);
  }
  return getMediaImageUrl(media);
}

export function getRobotPicUrl(media: Media): string | undefined {
  if (media.type === 'imgur') {
    return imgurThumbUrl(media.direct_url, 'm') ?? getMediaImageUrl(media);
  }
  return getMediaThumbUrl(media);
}

export function getRobotPicLinkUrl(media: Media): string | undefined {
  if (media.type === 'imgur') {
    return imgurThumbUrl(media.direct_url, 'h') ?? getMediaLinkUrl(media);
  }
  return getMediaLinkUrl(media);
}

/** Returns all embeddable image media (imgur, instagram-image, cd-thread, grabcad, onshape). */
export function getEmbedMedia(media: Media[]): EmbedMedia[] {
  return media.filter(isEmbedMedia);
}

/** Returns the link URL for a media item (where clicking should navigate). */
export function getMediaLinkUrl(media: Media): string | undefined {
  switch (media.type) {
    case 'imgur':
      return media.view_url || `https://imgur.com/${media.foreign_key}`;
    case 'instagram-image':
      return (
        media.view_url || `https://www.instagram.com/p/${media.foreign_key}/`
      );
    case 'cdphotothread':
      return media.details?.image_partial
        ? `https://www.chiefdelphi.com/media/img/${media.details.image_partial}`
        : undefined;
    case 'cd-thread':
      return `https://www.chiefdelphi.com/t/${media.foreign_key}`;
    case 'grabcad':
      return `https://grabcad.com/library/${media.foreign_key}`;
    case 'onshape':
      return `https://cad.onshape.com/documents/${media.foreign_key}`;
    case 'external-link':
      return media.foreign_key;
    case 'smugmug-album':
    case 'smugmug-photo':
      return media.details?.web_uri || media.view_url || undefined;
    default:
      return undefined;
  }
}

/** Returns all SmugMug album media. */
export function getSmugmugAlbums(media: Media[]): Media[] {
  return media.filter((m) => m.type === 'smugmug-album');
}

/** Returns all YouTube video media (as attached to an event, not webcasts). */
export function getEventVideos(media: Media[]): Media[] {
  return media.filter((m) => m.type === 'youtube');
}

/** Returns the display name for a CAD model media item. */
export function getCadModelName(media: Media): string {
  if (media.type === 'grabcad' || media.type === 'onshape') {
    return media.details?.model_name ?? 'CAD Model';
  }
  return 'CAD Model';
}

/** Returns all image-type media, sorted with preferred first. */
export function getImageMedia(media: Media[]): Media[] {
  return media
    .filter((m) => IMAGE_MEDIA_TYPES.has(m.type))
    .sort((a, b) => {
      if (a.preferred && !b.preferred) return -1;
      if (!a.preferred && b.preferred) return 1;
      return 0;
    });
}

function findPreferredRobotPic(media: Media[]): Media | undefined {
  return media.find((m) => IMAGE_MEDIA_TYPES.has(m.type) && m.preferred);
}

export function getTeamPreferredRobotPicMedium(
  media: Media[],
): string | undefined {
  const preferred = findPreferredRobotPic(media);
  return preferred ? getMediaImageUrl(preferred) : undefined;
}

export function getTeamPreferredRobotPicThumb(
  media: Media[],
): string | undefined {
  const preferred = findPreferredRobotPic(media);
  return preferred ? getRobotPicUrl(preferred) : undefined;
}
