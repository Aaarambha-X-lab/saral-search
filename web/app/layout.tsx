import "./css/style.css";

import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";

const geistSans = localFont({
  src: [{ path: "../public/fonts/geist-sans.woff2", weight: "100 900", style: "normal" }],
  variable: "--font-geist",
  display: "swap",
});

const nacelle = localFont({
  src: [
    { path: "../public/fonts/nacelle-regular.woff2", weight: "400", style: "normal" },
    { path: "../public/fonts/nacelle-italic.woff2", weight: "400", style: "italic" },
    { path: "../public/fonts/nacelle-semibold.woff2", weight: "600", style: "normal" },
    { path: "../public/fonts/nacelle-semibolditalic.woff2", weight: "600", style: "italic" },
  ],
  variable: "--font-nacelle",
  display: "swap",
});

const dmMono = localFont({
  src: [
    { path: "../public/fonts/dm-mono-400.woff2", weight: "400", style: "normal" },
    { path: "../public/fonts/dm-mono-500.woff2", weight: "500", style: "normal" },
  ],
  variable: "--font-dm-mono",
  display: "swap",
});

const instrumentSerif = localFont({
  src: [
    { path: "../public/fonts/instrument-serif-400.woff2", weight: "400", style: "normal" },
    { path: "../public/fonts/instrument-serif-400-italic.woff2", weight: "400", style: "italic" },
  ],
  variable: "--font-instrument",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Anvi Search · Enterprise In-VPC Solr 10 Hybrid Search Platform",
  description:
    "Endeca migration instrument & cross-lingual semantic commerce search built on Apache Solr 10, PostgreSQL 17, and local ONNX Runtime.",
  manifest: "/manifest.webmanifest",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  colorScheme: "dark light",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" data-theme="dark">
      <head>
        <meta name="text-scale" content="scale" />
      </head>
      <body
        className={`${geistSans.variable} ${nacelle.variable} ${dmMono.variable} ${instrumentSerif.variable} font-inter text-base antialiased`}
      >
        <div className="flex min-h-dvh flex-col overflow-x-clip">
          {children}
        </div>
      </body>
    </html>
  );
}
