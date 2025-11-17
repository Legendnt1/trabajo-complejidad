import json
import networkx as nx
from tkinter import Tk, Frame, Label, Button, ttk, messagebox
from tkinter.scrolledtext import ScrolledText
from pyvis.network import Network
import tempfile
import webbrowser
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg


"""
Cargador de datos para la simulación de red P2P.
Carga usuarios, archivos, posesión de archivos y latencias desde archivos JSON.
"""
class CargadorDatos:
    """Carga usuarios, archivos, posesión de archivos y latencias para construir la red P2P."""
    def __init__(self, ruta_usuarios, ruta_archivos, ruta_posesion, ruta_latencias):
        # Diccionarios y grafo para almacenar datos
        self.usuarios = {}
        self.archivos = {}
        self.posesion_por_usuario = {}
        self.grafo = nx.Graph()

        # Carga secuencial de fuentes de datos
        self._cargar_usuarios(ruta_usuarios)
        self._cargar_archivos(ruta_archivos)
        self._cargar_posesion(ruta_posesion)
        self._cargar_latencias(ruta_latencias)

    def _cargar_usuarios(self, ruta):
        """Lee el archivo JSON de usuarios y almacena id → nombre."""
        with open(ruta, encoding="utf-8") as f:
            datos = json.load(f)
        self.usuarios = {u["id"]: u["nombre"] for u in datos}

    def _cargar_archivos(self, ruta):
        """Lee el archivo JSON de archivos y almacena id → info, más lista para combobox."""
        with open(ruta, encoding="utf-8") as f:
            datos = json.load(f)
        self.archivos = {a["id"]: a for a in datos}
        self.lista_archivos = [f"{a['id']} - {a['nombre']}" for a in datos]

    def _cargar_posesion(self, ruta):
        """Lee JSON de posesión y almacena qué archivos tiene cada usuario."""
        with open(ruta, encoding="utf-8") as f:
            datos = json.load(f)
        for usuario_id, archivos in datos.items():
            self.posesion_por_usuario[int(usuario_id)] = set(archivos)

    def _cargar_latencias(self, ruta):
        """Lee JSON de latencias y añade aristas al grafo con peso 'weight'."""
        with open(ruta, encoding="utf-8") as f:
            datos = json.load(f)
        for par, peso in datos.items():
            if "_" in par:
                try:
                    u, v = map(int, par.split("_"))
                    self.grafo.add_edge(u, v, weight=peso)
                except ValueError:
                    # Omitir entradas inválidas
                    continue

"""
Algoritmo de Dijkstra para distribución óptima de chunks en red P2P.
Distribuye los chunks de un archivo entre los poseedores minimizando el tiempo máximo de descarga.
"""
class Dijkstra:
    """Distribuye chunks de forma óptima minimizando el tiempo máximo de descarga."""
    def __init__(self, grafo: nx.Graph):
        self.grafo = grafo

    def distribuir_y_calcular(self, id_origen, id_archivo, posesion_por_usuario, archivos):
        """
        Divide los chunks entre los poseedores del archivo de forma que el tiempo
        total (max completion) sea mínimo. Se usa heurística de programación de
        tareas en máquinas: asignar cada chunk al nodo con menor tiempo acumulado.
        Devuelve lista de (usuario, camino, tiempo_unitario, chunks_asignados).
        """
        # Obtener info del archivo
        info = archivos.get(id_archivo)
        if not info:
            raise ValueError("Archivo no encontrado.")

        num_chunks = info.get("num_chunks", 1)
        # Filtrar nodos que poseen el archivo
        poseedores = []
        for uid, archivos_user in posesion_por_usuario.items():
            if id_archivo in archivos_user and self.grafo.has_node(uid):
                try:
                    camino = nx.dijkstra_path(self.grafo, id_origen, uid, weight="weight")
                    tiempo = sum(
                        self.grafo[camino[i]][camino[i+1]]['weight']
                        for i in range(len(camino)-1)
                    )
                    poseedores.append({
                        'usuario': uid,
                        'camino': camino,
                        'tiempo_unitario': tiempo,
                        'asignados': 0,
                        'tiempo_acumulado': 0.0
                    })
                except nx.NetworkXNoPath:
                    continue
        if not poseedores:
            return []

        # Asignación de chunks uno a uno
        for _ in range(num_chunks):
            # Ordenar por menor tiempo acumulado
            poseedores.sort(key=lambda x: x['tiempo_acumulado'])
            # Tomar el primero y asignar un chunk
            nodo = poseedores[0]
            nodo['asignados'] += 1
            nodo['tiempo_acumulado'] += nodo['tiempo_unitario']

        # Construir resultados
        resultados = []
        for entry in poseedores:
            if entry['asignados'] > 0:
                resultados.append(
                    (entry['usuario'], entry['camino'], entry['tiempo_unitario'], entry['asignados'])
                )
        # Ordenar resultados por tiempo_unitario ascendente
        return sorted(resultados, key=lambda x: x[2])


"""
Visualizador de red y gráficos para la simulación P2P.
Utiliza PyVis para red interactiva y Matplotlib para gráficos de barras.
"""
class Visualizador:
    """Dibuja gráficos estáticos y muestra red interactiva en HTML."""
    def __init__(self, grafo: nx.Graph):
        self.grafo = grafo

    def graficar_barras(self, marco, resultados, max_barras):
        """Genera un gráfico de barras con longitud de rutas (saltos) de Top N."""
        # Limpiar contenedor
        for w in marco.winfo_children():
            w.destroy()

        top = sorted(resultados, key=lambda x: x[2])[:max_barras]
        etiquetas = [str(u) for u, *_ in top]
        saltos = [len(camino) - 1 for _, camino, _, _ in top]

        fig, ax = plt.subplots(figsize=(6, 4))
        ax.bar(etiquetas, saltos)
        ax.set_title("Saltos en rutas al destino")
        ax.set_xlabel("Nodo destino")
        ax.set_ylabel("Número de saltos")
        ax.tick_params(axis='x', labelrotation=90)

        lienzo = FigureCanvasTkAgg(fig, master=marco)
        lienzo.draw()
        lienzo.get_tk_widget().pack(fill="both", expand=True)

    def mostrar_interactivo(self, origen, resultados):
        """Crea archivo HTML con PyVis, añade buscador de nodos y enfoca origen por defecto."""
        net = Network(height="100vh", width="100%", bgcolor="#ffffff", font_color="black", notebook=True)
        net.barnes_hut()

        destinos = {u for u, *_ in resultados}
        nodos, aristas = set(), set()
        for u, camino, _, _ in resultados:
            nodos.update(camino)
            for i in range(len(camino) - 1):
                aristas.add(tuple(sorted((camino[i], camino[i + 1]))))

        # Añadir nodos
        for n in nodos:
            if n == origen:
                net.add_node(n, label=f"Origen: {n}", color="green", shape="star")
            elif n in destinos:
                ch = next(x[3] for x in resultados if x[0] == n)
                net.add_node(n, label=f"Destino: {n}\nChunks: {ch}", color="red")
            else:
                net.add_node(n, label=f"Intermedio: {n}", color="lightgray")

        # Añadir aristas
        for u, v in aristas:
            peso = self.grafo[u][v]['weight']
            net.add_edge(u, v, value=peso, title=f"Latencia: {peso:.2f}s")

        # Generar HTML temporal
        with tempfile.NamedTemporaryFile('w', delete=False, suffix='.html') as tmp:
            net.show(tmp.name)
            # Inyectar buscador y enfoque del origen
            html = open(tmp.name, 'r', encoding='utf-8').read()
            buscador = f"""
                <div style='position:absolute; top:10px; left:10px; z-index:999;'>
                    <input type='text' id='search' placeholder='Buscar nodo...' style='padding:4px;'>
                    <button onclick='searchNode()' style='padding:4px;'>Buscar</button>
                </div>
                <script>
                    function searchNode() {{
                        var q = document.getElementById('search').value;
                        var nodes = network.body.data.nodes.get();
                        var found = nodes.find(n => n.id == q || n.label.includes(q));
                        if (found) network.focus(found.id, {{scale:1.5}});
                        else alert('Nodo no encontrado: ' + q);
                    }}
                    network.once('afterDrawing', function() {{ network.focus({origen}, {{scale:1.5}}); }});
                </script>""".replace('{origen}', str(origen))
            html = html.replace('<body>', '<body>' + buscador)
            with open(tmp.name, 'w', encoding='utf-8') as f:
                f.write(html)
            webbrowser.open(tmp.name)


"""
Interfaz gráfica de usuario en Tkinter para simulación de descarga P2P distribuida.
Permite seleccionar usuario origen, archivo a descargar y ver resultados.
"""
class AplicacionSimulacionP2P:
    """Interfaz gráfica de usuario en Tkinter para simulación de descarga P2P distribuida."""
    def __init__(self, raiz):
        self.raiz = raiz
        self.raiz.title("Simulación Red P2P - Descarga Distribuida")
        self.raiz.geometry("1600x900")

        # Instanciar cargador y otros servicios
        cargador = CargadorDatos(
            ruta_usuarios="dataset/usuarios.json",
            ruta_archivos="dataset/archivos.json",
            ruta_posesion="dataset/posesion_archivos.json",
            ruta_latencias="dataset/ejemplo_latencias.json"
        )
        self.calculadora = Dijkstra(cargador.grafo)
        self.visualizador = Visualizador(cargador.grafo)
        self.cargador = cargador

        # Construir UI
        self._crear_interfaz()

    def _crear_interfaz(self):
        """Configura los elementos visuales (combobox, botones, frames)."""
        barra = Frame(self.raiz, bg="#e0f7fa")
        barra.pack(fill="x", pady=10)

        Label(barra, text="Usuario origen:", bg="#e0f7fa").pack(side="left", padx=5)
        self.combo_origen = ttk.Combobox(barra, values=list(self.cargador.usuarios.values()))
        self.combo_origen.pack(side="left", padx=5)

        Label(barra, text="Archivo a descargar:", bg="#e0f7fa").pack(side="left", padx=5)
        self.combo_archivo = ttk.Combobox(barra, values=self.cargador.lista_archivos, width=30)
        self.combo_archivo.pack(side="left", padx=5)

        Button(barra, text="Calcular descarga", bg="#00bcd4", fg="white",
               command=self._on_calcular).pack(side="left", padx=10)
        Button(barra, text="Ver grafo interactivo", bg="#4caf50", fg="white",
               command=self._on_interactivo).pack(side="left", padx=10)

        panel = Frame(self.raiz)
        panel.pack(fill="both", expand=True)

        # Panel de resumen
        self.panel_resumen = Frame(panel, bg="white", width=300)
        self.panel_resumen.pack(side="left", fill="both", expand=True, padx=10, pady=10)
        Label(self.panel_resumen, text="Resumen de descarga",
              bg="white", font=("Arial", 12, "bold")).pack(anchor="nw")
        self.etiqueta_estadisticas = Label(self.panel_resumen, text="", bg="white",
                                           justify="left", font=("Courier", 10))
        self.etiqueta_estadisticas.pack(anchor="nw")

        # Panel para gráfico de barras
        self.panel_grafico = Frame(panel, bg="white")
        self.panel_grafico.pack(side="left", fill="both", expand=True, padx=10, pady=10)

        # Panel de texto detallado
        self.area_texto = ScrolledText(panel, width=60, font=("Courier", 10))
        self.area_texto.pack(side="right", fill="both", expand=True, padx=10, pady=10)

    def _on_calcular(self):
        """Evento al presionar 'Calcular descarga': obtiene IDs, calcula resultados y actualiza UI."""
        nombre_origen = self.combo_origen.get()
        archivo_sel = self.combo_archivo.get()
        if not nombre_origen or not archivo_sel:
            messagebox.showwarning("Advertencia", "Selecciona usuario y archivo.")
            return

        # Mapear nombres a IDs
        id_origen = next((uid for uid, nom in self.cargador.usuarios.items() if nom == nombre_origen), None)
        id_archivo = int(archivo_sel.split(" - ")[0])

        resultados = self.calculadora.distribuir_y_calcular(
            id_origen, id_archivo,
            self.cargador.posesion_por_usuario,
            self.cargador.archivos
        )
        if not resultados:
            messagebox.showinfo("Información", "No se encontró ruta o poseedor.")
            return

        self.ultima_simulacion = (id_origen, resultados)
        self._actualizar_resumen_y_grafico(resultados, self.cargador.archivos[id_archivo])

    def _actualizar_resumen_y_grafico(self, resultados, info_archivo):
        """Actualiza estadísticas, texto detallado y gráfico de barras."""
        tiempos = resultados
        # Calcular métricas
        tiempo_max = max(t[2] for t in tiempos)
        total_chunks = sum(t[3] for t in tiempos)
        promedio_saltos = sum(len(c) - 1 for _, c, _, _ in tiempos) // len(tiempos)

        # Mostrar estadísticas
        self.etiqueta_estadisticas.config(
            text=(f"Usuarios involucrados: {len({u for u, *_ in tiempos})}\n"
                  f"Saltos promedio: {promedio_saltos}\n"
                  f"Chunks totales: {total_chunks}\n"
                  f"Tiempo estimado: {int(tiempo_max)//3600}h {int(tiempo_max)%3600//60}m {int(tiempo_max)%60}s")
        )

        # Detalle texto
        detalles = f"📦 Archivo: {info_archivo['nombre']} ({info_archivo.get('num_chunks',1)} chunks)\n"
        for u, camino, t, ch in tiempos:
            detalles += f"📍 {ch} chunks desde nodo {u}: ruta {'->'.join(map(str, camino))} ({t:.2f}s)\n"
        detalles += f"\n🕒 Tiempo total: {int(tiempo_max)//3600}h {int(tiempo_max)%3600//60}m {int(tiempo_max)%60}s"
        self.area_texto.delete("1.0", "end")
        self.area_texto.insert("end", detalles)

        # Graficar Top N barras
        self.visualizador.graficar_barras(self.panel_grafico, resultados, min(info_archivo.get('num_chunks',1), 30))

    def _on_interactivo(self):
        """Evento al presionar 'Ver grafo interactivo': abre vista HTML en navegador."""
        if not hasattr(self, 'ultima_simulacion'):
            messagebox.showinfo("Información", "Primero calcula una descarga.")
            return
        origen, resultados = self.ultima_simulacion
        self.visualizador.mostrar_interactivo(origen, resultados)

# Main para ejecutar la aplicación
if __name__ == '__main__':
    raiz = Tk()
    app = AplicacionSimulacionP2P(raiz)
    raiz.mainloop()
