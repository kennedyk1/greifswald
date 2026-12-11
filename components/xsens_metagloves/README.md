# MANUS Xsens Metagloves container adapter

The Docker recipe for this adapter is in [`DOCKER/manus`](../../DOCKER/manus).

The image extracts the supplied MANUS SDK archive, builds its ROS 2 publisher and starts it only on the computer selected by `manus.host` in `config/station.yaml`.

Direct Integrated mode requires a **genuine MANUS USB license stick and an original, valid Integrated SDK license acquired directly from MANUS**. The container supplies no license or activation. The project permits only the original manufacturer-issued license and does not authorize alternative licensing methods or bypasses. See the [MANUS image license requirements](../../DOCKER/manus/README.md#mandatory-manus-license-and-usb-license-stick).

Before building, materialize the SDK archive with:

```bash
git lfs pull
```

When `manus.enabled: true`, start the normal station profile on the assigned computer. Inspect the actual topics with the Docker `doctor` service; the SDK normally exposes `/manus_glove_0`.

Remote MANUS Core mode is intentionally not exposed by the current image because it requires a separate compatible gRPC/Protobuf build and remote endpoint configuration.
