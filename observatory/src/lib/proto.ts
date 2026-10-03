import { computed } from "vue";
import { useRoute } from "vue-router";
import { useProtosStore } from "@/stores/protos";

/** The Proto of the route: its name, and its state once read (undefined when there is none of that name). */
export function useCurrentProto() {
  const route = useRoute();
  const protos = useProtosStore();
  const name = computed(() => String(route.params.name));
  const proto = computed(() => protos.protos?.find((candidate) => candidate.name === name.value));
  return { name, proto };
}
