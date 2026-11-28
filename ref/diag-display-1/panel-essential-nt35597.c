// SPDX-License-Identifier: GPL-2.0-only
/*
 * Novatek NT35597 1440x2560 DSC command mode panel of the Essential PH-1.
 * Init sequence and timings from the downstream
 * qcom,mdss_dsi_nt35597_dsc_wqxga_cmd_mata panel node.
 */

#include <linux/delay.h>
#include <linux/gpio/consumer.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/regulator/consumer.h>

#include <drm/drm_mipi_dsi.h>
#include <drm/drm_modes.h>
#include <drm/drm_panel.h>
#include <drm/drm_probe_helper.h>
#include <drm/display/drm_dsc.h>
#include <drm/display/drm_dsc_helper.h>

#include <video/mipi_display.h>

static const char * const essential_nt35597_supply_names[] = {
	"vddio",	/* pm8998 l14 */
	"avdd",		/* pmi8998 LAB */
	"avee",		/* pmi8998 IBB */
};

struct essential_nt35597 {
	struct drm_panel panel;
	struct mipi_dsi_device *dsi;
	struct drm_dsc_config dsc;
	struct gpio_desc *reset_gpio;
	struct regulator_bulk_data supplies[ARRAY_SIZE(essential_nt35597_supply_names)];
};

static inline struct essential_nt35597 *to_essential_nt35597(struct drm_panel *panel)
{
	return container_of(panel, struct essential_nt35597, panel);
}

static void essential_nt35597_reset(struct essential_nt35597 *ctx)
{
	/* qcom,mdss-dsi-reset-sequence = <1 1>, <0 1>, <1 20> */
	gpiod_set_value_cansleep(ctx->reset_gpio, 0);
	usleep_range(1000, 2000);
	gpiod_set_value_cansleep(ctx->reset_gpio, 1);
	usleep_range(1000, 2000);
	gpiod_set_value_cansleep(ctx->reset_gpio, 0);
	msleep(20);
}

static int essential_nt35597_on(struct essential_nt35597 *ctx)
{
	struct mipi_dsi_device *dsi = ctx->dsi;
	struct mipi_dsi_multi_context dsi_ctx = { .dsi = dsi };
	struct drm_dsc_picture_parameter_set pps;

	dsi->mode_flags |= MIPI_DSI_MODE_LPM;

	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xff, 0x10);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xfb, 0x01);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xe5, 0x01);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xba, 0x03);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x35, 0x00);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xbb, 0x10);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xb0, 0x03);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xc0, 0x03);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xff, 0xe0);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xfb, 0x01);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x6b, 0x3d);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x6c, 0x3d);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x6d, 0x3d);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x6e, 0x3d);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x6f, 0x3d);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x35, 0x02);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x36, 0x72);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x37, 0x10);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0x08, 0xc0);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xff, 0x10);
	mipi_dsi_dcs_exit_sleep_mode_multi(&dsi_ctx);
	mipi_dsi_msleep(&dsi_ctx, 112);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xff, 0x24);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xfb, 0x01);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xc4, 0x20);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xc5, 0x36);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xc6, 0x00);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xc7, 0x02);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xc9, 0xff);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xca, 0xa9);
	mipi_dsi_dcs_write_seq_multi(&dsi_ctx, 0xff, 0x10);
	mipi_dsi_dcs_set_display_on_multi(&dsi_ctx);
	mipi_dsi_msleep(&dsi_ctx, 48);

	/* Downstream enables compression and sends the PPS after the on sequence */
	mipi_dsi_compression_mode_multi(&dsi_ctx, true);
	drm_dsc_pps_payload_pack(&pps, &ctx->dsc);
	mipi_dsi_picture_parameter_set_multi(&dsi_ctx, &pps);

	dsi->mode_flags &= ~MIPI_DSI_MODE_LPM;

	return dsi_ctx.accum_err;
}

static int essential_nt35597_off(struct essential_nt35597 *ctx)
{
	struct mipi_dsi_device *dsi = ctx->dsi;
	struct mipi_dsi_multi_context dsi_ctx = { .dsi = dsi };

	dsi->mode_flags &= ~MIPI_DSI_MODE_LPM;

	mipi_dsi_dcs_set_display_off_multi(&dsi_ctx);
	mipi_dsi_msleep(&dsi_ctx, 17);
	mipi_dsi_dcs_enter_sleep_mode_multi(&dsi_ctx);
	mipi_dsi_msleep(&dsi_ctx, 67);

	return dsi_ctx.accum_err;
}

static int essential_nt35597_prepare(struct drm_panel *panel)
{
	struct essential_nt35597 *ctx = to_essential_nt35597(panel);
	int ret, i;

	/* Downstream enables vddio, LAB, IBB in order, then waits 10 ms */
	for (i = 0; i < ARRAY_SIZE(ctx->supplies); i++) {
		ret = regulator_enable(ctx->supplies[i].consumer);
		if (ret) {
			while (--i >= 0)
				regulator_disable(ctx->supplies[i].consumer);
			return ret;
		}
	}
	msleep(10);

	essential_nt35597_reset(ctx);

	ret = essential_nt35597_on(ctx);
	if (ret < 0) {
		gpiod_set_value_cansleep(ctx->reset_gpio, 1);
		regulator_bulk_disable(ARRAY_SIZE(ctx->supplies), ctx->supplies);
		return ret;
	}

	return 0;
}

static int essential_nt35597_unprepare(struct drm_panel *panel)
{
	struct essential_nt35597 *ctx = to_essential_nt35597(panel);
	int ret;

	ret = essential_nt35597_off(ctx);
	if (ret < 0)
		dev_err(panel->dev, "Failed to un-initialize panel: %d\n", ret);

	gpiod_set_value_cansleep(ctx->reset_gpio, 1);
	regulator_bulk_disable(ARRAY_SIZE(ctx->supplies), ctx->supplies);

	return 0;
}

static const struct drm_display_mode essential_nt35597_mode = {
	.clock = (1440 + 104 + 12 + 36) * (2560 + 156 + 1 + 155) * 60 / 1000,
	.hdisplay = 1440,
	.hsync_start = 1440 + 104,
	.hsync_end = 1440 + 104 + 12,
	.htotal = 1440 + 104 + 12 + 36,
	.vdisplay = 2560,
	.vsync_start = 2560 + 156,
	.vsync_end = 2560 + 156 + 1,
	.vtotal = 2560 + 156 + 1 + 155,
	.width_mm = 66,
	.height_mm = 129,
	.type = DRM_MODE_TYPE_DRIVER,
};

static int essential_nt35597_get_modes(struct drm_panel *panel,
				       struct drm_connector *connector)
{
	return drm_connector_helper_get_modes_fixed(connector, &essential_nt35597_mode);
}

static const struct drm_panel_funcs essential_nt35597_panel_funcs = {
	.prepare = essential_nt35597_prepare,
	.unprepare = essential_nt35597_unprepare,
	.get_modes = essential_nt35597_get_modes,
};

static int essential_nt35597_probe(struct mipi_dsi_device *dsi)
{
	struct device *dev = &dsi->dev;
	struct essential_nt35597 *ctx;
	int ret, i;

	ctx = devm_drm_panel_alloc(dev, struct essential_nt35597, panel,
				   &essential_nt35597_panel_funcs,
				   DRM_MODE_CONNECTOR_DSI);
	if (IS_ERR(ctx))
		return PTR_ERR(ctx);

	for (i = 0; i < ARRAY_SIZE(ctx->supplies); i++)
		ctx->supplies[i].supply = essential_nt35597_supply_names[i];

	ret = devm_regulator_bulk_get(dev, ARRAY_SIZE(ctx->supplies),
				      ctx->supplies);
	if (ret < 0)
		return dev_err_probe(dev, ret, "Failed to get regulators\n");

	/* The bootloader leaves the panel on (continuous splash) */
	ctx->reset_gpio = devm_gpiod_get(dev, "reset", GPIOD_OUT_HIGH);
	if (IS_ERR(ctx->reset_gpio))
		return dev_err_probe(dev, PTR_ERR(ctx->reset_gpio),
				     "Failed to get reset-gpios\n");

	ctx->dsi = dsi;
	mipi_dsi_set_drvdata(dsi, ctx);

	dsi->lanes = 4;
	dsi->format = MIPI_DSI_FMT_RGB888;
	dsi->mode_flags = MIPI_DSI_MODE_LPM | MIPI_DSI_CLOCK_NON_CONTINUOUS |
			  MIPI_DSI_MODE_DSC_ALL_SLICES_IN_PKT;

	ctx->panel.prepare_prev_first = true;

	ret = drm_panel_of_backlight(&ctx->panel);
	if (ret)
		return dev_err_probe(dev, ret, "Failed to get backlight\n");

	drm_panel_add(&ctx->panel);

	/* downstream config2: two DSC encoders merged onto one DSI link */
	ctx->dsc.dsc_version_major = 1;
	ctx->dsc.dsc_version_minor = 1;
	ctx->dsc.slice_height = 32;
	ctx->dsc.slice_width = 720;
	ctx->dsc.slice_count = 1440 / ctx->dsc.slice_width;
	ctx->dsc.bits_per_component = 8;
	ctx->dsc.bits_per_pixel = 8 << 4; /* 4 fractional bits */
	ctx->dsc.block_pred_enable = true;

	dsi->dsc = &ctx->dsc;

	ret = mipi_dsi_attach(dsi);
	if (ret < 0) {
		dev_err_probe(dev, ret, "Failed to attach to DSI host\n");
		drm_panel_remove(&ctx->panel);
		return ret;
	}

	return 0;
}

static void essential_nt35597_remove(struct mipi_dsi_device *dsi)
{
	struct essential_nt35597 *ctx = mipi_dsi_get_drvdata(dsi);
	int ret;

	ret = mipi_dsi_detach(dsi);
	if (ret < 0)
		dev_err(&dsi->dev, "Failed to detach from DSI host: %d\n", ret);

	drm_panel_remove(&ctx->panel);
}

static const struct of_device_id essential_nt35597_of_match[] = {
	{ .compatible = "essential,mata-nt35597" },
	{ /* sentinel */ }
};
MODULE_DEVICE_TABLE(of, essential_nt35597_of_match);

static struct mipi_dsi_driver essential_nt35597_driver = {
	.probe = essential_nt35597_probe,
	.remove = essential_nt35597_remove,
	.driver = {
		.name = "panel-essential-nt35597",
		.of_match_table = essential_nt35597_of_match,
	},
};
module_mipi_dsi_driver(essential_nt35597_driver);

MODULE_DESCRIPTION("DRM driver for the NT35597 DSC cmd mode panel of the Essential PH-1");
MODULE_LICENSE("GPL");
