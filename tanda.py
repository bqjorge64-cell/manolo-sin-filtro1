"""Prepara una tanda de episodios de diciembre para revisión."""

import argparse
import json
import logging
from datetime import date
from pathlib import Path
from types import SimpleNamespace

from animar import run, write_json
from generar import read_history
from publicar import prepare

TEMAS = (
    'Una subasta de sillas de oficina', 'El amigo invisible del departamento de compras',
    'Una huelga de calendarios compartidos', 'Un festival de respuestas automáticas',
    'Una reunión para decidir el olor de la oficina', 'Una inspección de la nevera comunitaria',
    'La cola virtual para usar la grapadora', 'Un concurso de puntualidad por videollamada',
    'La mudanza del despacho a un ascensor', 'El árbol de Navidad de los recibos pendientes',
    'Un simulacro de caída de internet', 'El brindis de la cena de empresa',
    'Un cliente contrata un aplauso profesional', 'Un robot de limpieza asciende a supervisor',
    'La guardia de Nochebuena con el buzón', 'El parte laboral de una cesta navideña',
    'Una formación para silenciar notificaciones', 'El alquiler por minutos de una ventana',
    'Las inocentadas del canal de soporte', 'Un consultor cobra por los paréntesis',
    'Una votación para cancelar el lunes', 'Las campanadas del control horario',
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inicio', type=int, choices=range(10, 32))
    parser.add_argument('fin', type=int, choices=range(10, 32))
    parser.add_argument('--dias', default="", help="Días pendientes separados por comas")
    args = parser.parse_args()
    if args.fin < args.inicio:
        parser.error('El día final debe ser igual o posterior al inicial')
    logging.basicConfig(level=logging.INFO, format='%(message)s')
    history_path = Path('.estado/historias.json')
    history = read_history(history_path)
    failed = []
    selected = {int(day) for day in args.dias.split(",")} if args.dias else set(range(10, 32))
    for day in sorted(selected.intersection(range(args.inicio, args.fin + 1))):
        scheduled = date(2026, 12, day)
        folder = Path('tanda') / scheduled.isoformat()
        settings = SimpleNamespace(demo=False, output=folder, voices=Path('voces'),
                                   history=history_path, topic=TEMAS[day - 10] + ". Usa exclusivamente Manolo, Jefe y Laura durante todo el episodio. Limita la trama a dos lugares. Para los hashtags escribe tres expresiones juntas con # delante de cada una, por ejemplo #ReunionAbsurda, sin espacios internos ni guiones.")
        print(f'Preparando episodio del {scheduled}: {settings.topic}', flush=True)
        try:
            run(settings)
            manifest = prepare(folder)
        except (OSError, ValueError, RuntimeError) as error:
            failed.append(str(scheduled))
            print(f'::error::{scheduled}: {error}', flush=True)
            continue
        history.append(json.loads((folder / "entrada_historial.json").read_text(encoding="utf-8")))
        write_json(history_path, history)
        print(f'Episodio aprobado para revisión: {scheduled} — {manifest["titulo"]}', flush=True)
    if failed:
        raise SystemExit('Episodios pendientes: ' + ', '.join(failed))


if __name__ == '__main__':
    main()
