import type {Metadata} from "next";
import "@fontsource/dm-sans/latin-400.css";
import "@fontsource/dm-sans/latin-500.css";
import "@fontsource/dm-sans/latin-600.css";
import "@fontsource/dm-sans/latin-700.css";
import "@fontsource/ibm-plex-mono/latin-500.css";
import "maplibre-gl/dist/maplibre-gl.css";
import "./style.css";
export const metadata:Metadata = {title:"Vilnius Tomorrow · The neighbourhood atlas", description:"Explore dated maps of cafés and restaurants across Vilnius, Lithuania."};
export default function Layout({children}:{children:React.ReactNode}) {
  return <html lang="en"><body>{children}</body></html>;
}
