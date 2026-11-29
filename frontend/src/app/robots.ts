import type { MetadataRoute } from "next";

/** The landing and legal pages are public; the app and auth screens are not for search engines. */
export default function robots(): MetadataRoute.Robots {
  return {
    rules: { userAgent: "*", allow: "/", disallow: ["/app", "/sign-in", "/sign-up", "/styleguide"] },
  };
}
