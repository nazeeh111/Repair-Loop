# Third-party materials

The implementation is MIT licensed. The following components retain their own licenses.

- The UI includes unmodified Latin 1 web fonts from [IBM Plex](https://github.com/IBM/plex/tree/ba3013d72a8419a22c758cc51c44e04ac7ea565b), consisting of Sans Regular, Medium and SemiBold and Mono Regular. Copyright 2017 IBM Corp. The [SIL Open Font License 1.1](repair_loop/static/PLEX-LICENSE.txt) accompanies the fonts and is embedded in the offline review and benchmark explorer.
- [Langfuse](https://github.com/langfuse/langfuse-python) and [OpenTelemetry](https://github.com/open-telemetry/opentelemetry-python) are optional dependencies. Their servers and SDK sources are not bundled.
- Two minimal public problem inputs are attributed in the [study guide](research/README.md#public-issue-reproductions). The wrappers and additional test requests belong to this repository. No corpus of production data or user conversations is redistributed.
- The local model supplement identifies separately provisioned weights and a compiled worker by digest. It includes only generated decisions on synthetic data, along with the measurements and code needed to check them.
