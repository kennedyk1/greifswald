#!/usr/bin/env python3
import rclpy
from rclpy.node import Node
from xsens_srvs.srv import Trigger


class XsensAutoReady(Node):
    def __init__(self):
        super().__init__('xsens_auto_ready')

        # Create a client for the "get_ready" service
        self.cli = self.create_client(Trigger, '/xsens_mtw_manager/get_ready')
        self.get_logger().info('Waiting for /xsens_mtw_manager/get_ready...')

        # Timer that runs every second
        self.timer = self.create_timer(1.0, self.try_call_service)

        # Delay before attempting the first service call (in seconds)
        self.startup_delay = 5.0
        self.elapsed = 0.0

        # Flag to avoid multiple simultaneous calls
        self._waiting_response = False

    def try_call_service(self):
        """Attempts to call the /get_ready service after an initial delay."""

        # Wait for the startup delay to pass
        if self.elapsed < self.startup_delay:
            self.elapsed += 1.0  # because the timer is 1 second
            self.get_logger().info(
                f"Waiting for MTws to connect... ({self.elapsed:.0f}s)"
            )
            return

        # Avoid calling again while waiting for a response
        if self._waiting_response:
            return

        # Check whether the service is available
        if not self.cli.wait_for_service(timeout_sec=0.1):
            self.get_logger().info('Service not available yet...')
            return

        # Service available → make the async request
        self.get_logger().info('Service available, calling get_ready...')
        req = Trigger.Request()
        future = self.cli.call_async(req)
        future.add_done_callback(self.response_callback)
        self._waiting_response = True

    def response_callback(self, future):
        """Handles the response from the service call."""
        self._waiting_response = False

        try:
            resp = future.result()
            self.get_logger().info(
                f'get_ready response: hardware_status={resp.hardware_status}'
            )

            # hardware_status == 0 → device not ready yet
            if resp.hardware_status == 0:
                self.get_logger().warn(
                    'Xsens not ready yet (hardware_status=0). '
                    'Retrying shortly...'
                )
                return

            # Any non-zero value = device ready
            self.get_logger().info(
                'Xsens is ready! Stopping automatic get_ready calls.'
            )
            # Stop the timer so no more calls are made
            self.timer.cancel()

        except Exception as e:
            self.get_logger().error(f'Failed to call get_ready: {e}')


def main(args=None):
    rclpy.init(args=args)
    node = XsensAutoReady()
    rclpy.spin(node)
    node.destroy_node()
    rclpy.shutdown()


if __name__ == '__main__':
    main()

