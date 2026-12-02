import { createBrowserRouter, RouterProvider } from "react-router";
import { AppShell } from "@/components/AppShell";
import { Overview } from "@/pages/Overview";
import { Emails } from "@/pages/Emails";
import { EmailDetail } from "@/pages/EmailDetail";
import { Evaluation } from "@/pages/Evaluation";
import { NotFound } from "@/pages/NotFound";

const router = createBrowserRouter([
  {
    element: <AppShell />,
    children: [
      { path: "/", element: <Overview /> },
      { path: "/emails", element: <Emails /> },
      { path: "/emails/:id", element: <EmailDetail /> },
      { path: "/evaluation", element: <Evaluation /> },
      { path: "*", element: <NotFound /> },
    ],
  },
]);

export function App() {
  return <RouterProvider router={router} />;
}
