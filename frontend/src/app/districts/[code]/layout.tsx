import React from "react";
import type { Metadata } from "next";
import { DISTRICT_SEO_BY_CODE, SITE_BASE_URL } from "@/lib/districts-meta";

interface Props {
  children: React.ReactNode;
  params: { code: string };
}

export function generateMetadata({ params }: { params: { code: string } }): Metadata {
  const meta = DISTRICT_SEO_BY_CODE[params.code];
  if (!meta) {
    return {
      title: "分區樓市走勢 | HK Property Pulse",
      description: "香港重點分區每日實質成交、放盤叫價、減價盤及銀行估價追蹤。",
    };
  }
  const url = `${SITE_BASE_URL}/districts/${meta.code}`;
  return {
    title: `${meta.nameZh} (${meta.nameEn}) 樓市成交與放盤走勢 | HK Property Pulse`,
    description: meta.descriptionZh,
    alternates: { canonical: url },
    openGraph: {
      title: `${meta.nameZh} 樓市成交與放盤走勢 | HK Property Pulse`,
      description: meta.descriptionZh,
      url,
      type: "website",
      locale: "zh_HK",
    },
  };
}

export default function DistrictLayout({ children, params }: Props) {
  const meta = DISTRICT_SEO_BY_CODE[params.code];
  const jsonLd = meta
    ? {
        "@context": "https://schema.org",
        "@type": "WebPage",
        name: `${meta.nameZh} (${meta.nameEn}) 樓市成交與放盤走勢`,
        description: meta.descriptionZh,
        url: `${SITE_BASE_URL}/districts/${meta.code}`,
        inLanguage: "zh-HK",
        breadcrumb: {
          "@type": "BreadcrumbList",
          itemListElement: [
            {
              "@type": "ListItem",
              position: 1,
              name: "主頁一覽",
              item: `${SITE_BASE_URL}/`,
            },
            {
              "@type": "ListItem",
              position: 2,
              name: meta.nameZh,
              item: `${SITE_BASE_URL}/districts/${meta.code}`,
            },
          ],
        },
      }
    : null;

  return (
    <>
      {jsonLd && (
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }}
        />
      )}
      {children}
    </>
  );
}
