"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "@/services/api";
import type { Page, Server } from "@/types/api";

export function useServerList() {
  return useQuery({ queryKey: ["servers", "all"], queryFn: () => api<Page<Server>>("/servers?page_size=200"), staleTime: 30_000 });
}
