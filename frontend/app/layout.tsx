import "./globals.css";
export const metadata = {
  title: "MedInvoice · Review workspace",
  description: "Synthetic invoice review",
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
