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
  title: "Anvi Search · Enterprise In-VPC Commerce Search & Endeca Migration Platform",
  description:
    "Human-crafted enterprise commerce search, cross-lingual retrieval, and self-explaining merchandising built on Apache Solr 10, PostgreSQL 17, and local ONNX Runtime.",
  manifest: "/manifest.webmanifest",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  colorScheme: "light dark",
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
      </head>
      <body className="antialiased">
        <div className="flex min-h-dvh flex-col overflow-x-clip">
          {children}
        </div>
      </body>
    </html>
  );
}
