import type { MetadataRoute } from 'next';

/**
 * Arama motorları ve harici yapay zeka tarayıcılarının uygulamayı
 * indekslemesini engeller.
 */
export default function robots(): MetadataRoute.Robots {
  return {
    rules: {
      userAgent: '*',
      disallow: '/',
    },
  };
}
