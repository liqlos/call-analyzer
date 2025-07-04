import type { Metadata } from "next";
import { Inter } from "next/font/google";
import "./globals.css";
import { Toaster } from "react-hot-toast";
import { AudioProvider } from "@/contexts/AudioContext";
import TopNav from "@/components/TopNav";
import AudioPlayer from "@/components/AudioPlayer";

const inter = Inter({ subsets: ["latin"] });

export const metadata: Metadata = {
  title: "Call Analyzer",
  description: "Semantic search through audio transcriptions",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="h-full">
      <body className={`${inter.className} flex flex-col h-full bg-gray-100`}>
        <AudioProvider>
          <div className="flex flex-col h-full">
            <TopNav />
            <main className="flex-1 overflow-y-auto">
              {children}
            </main>
            <AudioPlayer />
          </div>
          <Toaster position="bottom-center" />
        </AudioProvider>
      </body>
    </html>
  );
}
