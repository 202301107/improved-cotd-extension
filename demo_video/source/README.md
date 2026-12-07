# Demo video sources

The video runs the real pipeline on a 64-gate circuit built here (`common/make_illustrative_circuit.py`) with a Trojan inserted by `src/trojan/platform.py`.

```bash
python demo_video/source/common/make_illustrative_circuit.py   # circuit + Trojan -> common/data/
python demo_video/source/common/run_pipeline_for_video.py      # pipeline trace -> common/data/pipeline_trace.json
python demo_video/source/v2/extract_viz_data.py                # per-stage data for the animation
python demo_video/source/v2/build_video_v2.py                  # frames, narration, mp4, srt (needs requirements-build.txt)
```

Narration is offline text-to-speech (pyttsx3 using the Windows SAPI voice); there is no music or stock footage.
**Numbers note:** the video's on-screen figures were rendered from `v2/data/NUMBERS.csv` (a size-matched COP configuration), whereas the paper and presentation use `paper/source/data/paper_values.json` (analytic-threshold, post hoc). They differ for some populations; the video has not been re-rendered against `paper_values.json`.
