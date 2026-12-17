import "./css/style.css";

import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";

const plusJakarta = localFont({
  src: [
    {
      path: "../public/fonts/plus-jakarta-sans.woff2",
      weight: "500 800",
      style: "normal",
    },
  ],
  variable: "--font-jakarta",
  display: "swap",
  adjustFontFallback: "Arial",
  preload: true,
});

const dmSans = localFont({
  src: [
    {
      path: "../public/fonts/dm-sans.woff2",
      weight: "400 700",
      style: "normal",
    },
  ],
  variable: "--font-dm-sans",
  display: "swap",
  adjustFontFallback: "Arial",
  preload: true,
});

const dmMono = localFont({
  src: [
    { path: "../public/fonts/dm-mono-400.woff2", weight: "400", style: "normal" },
    { path: "../public/fonts/dm-mono-500.woff2", weight: "500", style: "normal" },
  ],
  variable: "--font-dm-mono",
  display: "swap",
  preload: false,
});

export const metadata: Metadata = {
  title: "Anvi Search · Sovereign In-VPC Hybrid Commerce Search & Merchandising",
  description:
    "Explainable In-VPC hybrid commerce search, cross-lingual 384-d ONNX retrieval, Smart Snippets, and Wagtail merchandising built on Apache Solr 10 and PostgreSQL 17.",
  keywords: [
    "enterprise commerce search",
    "in-vpc ecommerce search",
    "hybrid vector search",
    "Apache Solr 10 hybrid search",
    "Endeca migration",
    "Coveo alternative",
    "Algolia self-hosted alternative",
    "explainable merchandising workbench",
    "cross-lingual product search",
    "ONNX semantic search",
  ],
  robots: {
    index: true,
    follow: true,
  },
  alternates: {
    canonical: "/",
  },
  openGraph: {
    title: "Anvi Search · Sovereign In-VPC Hybrid Commerce Search & Merchandising",
    description:
      "Fuse Apache Solr 10 BM25 lexical precision with local 384-d ONNX vectors, Smart QA Snippets, and a pin-safe Wagtail Merchandiser Workbench — 100% inside your VPC.",
    type: "website",
    siteName: "Anvi Search",
    images: [
      {
        url: "/images/diagrams/01-architecture.jpg",
        width: 1408,
        height: 768,
        alt: "Anvi Search In-VPC System Topology",
      },
    ],
  },
  twitter: {
    card: "summary_large_image",
    title: "Anvi Search · Sovereign In-VPC Hybrid Commerce Search",
    description:
      "Explainable hybrid BM25 + 384-d ONNX commerce search and Wagtail merchandising running 100% inside your VPC.",
    images: ["/images/diagrams/01-architecture.jpg"],
  },
  manifest: "/manifest.webmanifest",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  colorScheme: "light dark",
};

const SOFTWARE_JSON_LD = {
  "@context": "https://schema.org",
  "@type": "SoftwareApplication",
  name: "Anvi Search",
  applicationCategory: "BusinessApplication",
  operatingSystem: "Linux, macOS",
  description:
    "Sovereign In-VPC hybrid commerce search, cross-lingual 384-d ONNX vector retrieval, and explainable Wagtail merchandising built on Apache Solr 10 and PostgreSQL 17.",
  featureList: [
    "Hybrid BM25 + 384-d ONNX Vector Reciprocal Rank Fusion",
    "Cross-Lingual Spanish and Regional Storefront Retrieval",
    "11-Stage Deterministic Explainable Ranking Pipeline",
    "Mounted Wagtail Merchandiser Workbench with Atomic Audit Log",
    "PostgreSQL 17 Single Source of Truth with Blue/Green Solr 10 Alias Swap",
  ],
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      data-theme="light"
      className={`${plusJakarta.variable} ${dmSans.variable} ${dmMono.variable}`}
    >
      <head>
        <meta name="text-scale" content="scale" />
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{ __html: JSON.stringify(SOFTWARE_JSON_LD) }}
        />
      </head>
      <body className="antialiased">
        <div className="flex min-h-dvh flex-col overflow-x-clip">
          {children}
        </div>
      </body>
    </html>
  );
}
