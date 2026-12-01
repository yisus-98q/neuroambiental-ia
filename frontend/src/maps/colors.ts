// Separado del componente del mapa para no cargar MapLibre (~1 MB) solo por los colores.
// Sin azules ni violetas (identidad blanco/verde); categorías distinguibles por luminosidad y tono cálido.
export const PALETTE = ["#8fe0b0", "#ffffff", "#e9c46a", "#3fa66b", "#f4a261", "#c4f0d6", "#1f7a4a", "#e76f51"];
export const ALERT_COLORS: Record<string, string> = { alto: "#c84040", medio: "#c98a12", bajo: "#8fe0b0" };
