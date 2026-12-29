import type { MetadataRoute } from "next";
import { DISTRICTS_META, SITE_BASE_URL } from "@/lib/districts-meta";

export default function sitemap(): MetadataRoute.Sitemap {
  const now = new Date();
  const baseRoutes: MetadataRoute.Sitemap = [
    {
      url: `${SITE_BASE_URL}/`,
      lastModified: now,
      changeFrequency: "daily",
      priority: 1.0,
    },
    {
      url: `${SITE_BASE_URL}/compare`,
      lastModified: now,
      changeFrequency: "daily",
      priority: 0.8,
    },
    {
      url: `${SITE_BASE_URL}/pipeline`,
      lastModified: now,
      changeFrequency: "daily",
      priority: 0.4,
    },
  ];

  const districtRoutes: MetadataRoute.Sitemap = DISTRICTS_META.map((d) => ({
    url: `${SITE_BASE_URL}/districts/${d.code}`,
    lastModified: now,
    changeFrequency: "daily",
    priority: 0.9,
  }));

  return [...baseRoutes, ...districtRoutes];
}
