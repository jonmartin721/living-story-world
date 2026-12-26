/** The address of a small copy of a picture in a world's media folder. */
export const smallPicture = (address: string) =>
  address.replace(
    /^\/worlds\/([^/]+)\/media\//,
    "/api/worlds/$1/images/small/",
  );

export const portraitOf = (slug: string, file: string) =>
  `/worlds/${slug}/media/portraits/${file}`;
