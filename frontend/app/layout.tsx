import "@fontsource/fira-sans/latin-400.css";
import "@fontsource/fira-sans/latin-400-italic.css";
import "@fontsource/fira-sans/latin-500.css";
import "@fontsource/fira-sans/latin-600.css";
import "@fontsource/fira-sans-condensed/latin-400.css";
import "@fontsource/fira-sans-condensed/latin-500.css";
import "@fontsource/fira-sans-condensed/latin-600.css";
import "@xyflow/react/dist/base.css";
import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";

const title = "The Resource Expedition";
const description = "Watch autonomous agents explore, organize and create other agents.";
const site = process.env.NEXT_PUBLIC_SITE_URL;

export const metadata: Metadata = {
  title,
  description,
  ...(site && {
    metadataBase: new URL(site),
    openGraph: { title, description, type: "website", url: site, images: [{ url: `${site}/preview.jpg`, width: 1200, height: 630 }] },
    twitter: { card: "summary_large_image", title, description, images: [`${site}/preview.jpg`] },
  }),
};

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
