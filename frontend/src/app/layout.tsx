import type { Metadata } from "next";
import "./globals.css";
import { ThemeProvider } from "@/lib/theme-context";
import { ColorSchemeProvider } from "@/lib/color-context";
import Navbar from "@/components/Navbar";

export const metadata: Metadata = {
  title: "HK Property Pulse | 香港樓市每日走勢追蹤系統",
  description:
    "追蹤香港十二大重點分區（含四小龍、長沙灣、南昌、奧運、紅磡、土瓜灣、將軍澳、青衣、荃灣、九龍灣、沙田、太古／鰂魚涌）每日私人屋苑及居屋實質成交、放盤叫價、減價盤比例、跨區屋苑對比與中原城市領先指數 (CCL) 走勢。",
};

const THEME_INIT_SCRIPT = `(function(){try{var s=localStorage.getItem('hkpp_theme');var m=(s==='paper'||s==='twilight'||s==='dark')?s:'paper';var r=document.documentElement;r.setAttribute('data-theme',m);r.classList.toggle('dark',m!=='paper');r.style.colorScheme=m==='paper'?'light':'dark';}catch(e){}})();`;

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="zh-HK" data-theme="paper" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_INIT_SCRIPT }} />
      </head>
      <body className="min-h-screen bg-canvas text-ink">
        <ThemeProvider>
          <ColorSchemeProvider>
            <Navbar />
            <main className="mx-auto max-w-[1440px] px-4 py-6 sm:px-6 pb-16">
              {children}
            </main>
          </ColorSchemeProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
