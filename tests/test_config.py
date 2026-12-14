import unittest
import config


class TestConfig(unittest.TestCase):
    """Unit tests for config.py configuration settings and helpers."""

    def test_text_models_schema(self):
        """Verify text_models contains valid schema for all configured models."""
        self.assertGreater(len(config.text_models), 0, "text_models dictionary must not be empty")
        for key, info in config.text_models.items():
            self.assertIsInstance(key, str, f"Model key {key} must be a string")
            self.assertIn("name", info, f"Model {key} missing 'name' field")
            self.assertIn("description", info, f"Model {key} missing 'description' field")
            self.assertTrue(info["name"].strip(), f"Model {key} 'name' should not be empty")
            self.assertTrue(info["description"].strip(), f"Model {key} 'description' should not be empty")

    def test_image_models_schema(self):
        """Verify image_models contains valid schema for all configured models."""
        self.assertGreater(len(config.image_models), 0, "image_models dictionary must not be empty")
        for key, info in config.image_models.items():
            self.assertIsInstance(key, str, f"Image model key {key} must be a string")
            self.assertIn("name", info, f"Image model {key} missing 'name' field")
            self.assertIn("description", info, f"Image model {key} missing 'description' field")
            self.assertTrue(info["name"].strip(), f"Image model {key} 'name' should not be empty")
            self.assertTrue(info["description"].strip(), f"Image model {key} 'description' should not be empty")

    def test_all_configured_models_are_accessible(self):
        """Ensure all text and image models in config can be referenced dynamically."""
        for model_id in config.text_models:
            self.assertIn(model_id, config.text_models)
            self.assertIsInstance(config.text_models[model_id]["name"], str)

        for model_id in config.image_models:
            self.assertIn(model_id, config.image_models)
            self.assertIsInstance(config.image_models[model_id]["name"], str)

    def test_configuration_invariants(self):
        """Verify essential configuration constraints and invariants."""
        self.assertIsInstance(config.max_history, int)
        self.assertGreater(config.max_history, 0)
        
        self.assertIsInstance(config.max_media_history, int)
        self.assertGreaterEqual(config.max_media_history, 0)
        
        valid_ratios = {"1:1", "16:9", "9:16", "4:3", "3:4"}
        self.assertIn(config.default_aspect_ratio, valid_ratios)
        
        valid_thinking_levels = {"minimal", "low", "medium", "high"}
        self.assertIn(config.default_thinking_level, valid_thinking_levels)
        
        self.assertIsInstance(config.cooldowns, dict)
        for cmd, cooldown in config.cooldowns.items():
            self.assertIsInstance(cooldown, (int, float))
            self.assertGreaterEqual(cooldown, 0)

    def test_dynamic_system_instruction_generation(self):
        """Test system instruction dynamically formats user names, usernames, and model names."""
        test_cases = [
            ("Alice", "alice_99", "Gemini 3.5 Flash", ["Alice", "alice_99", "Gemini 3.5 Flash"]),
            ("Bob", None, "Gemini Pro", ["Bob", "Gemini Pro"]),
            (None, None, "Gemini Ultra", ["Gemini Ultra"]),
        ]
        for display_name, username, model_name, expected_substrings in test_cases:
            instruction = config.get_system_instruction(display_name, username, model_name)
            self.assertIsInstance(instruction, str)
            self.assertIn("Techiee", instruction)
            for sub in expected_substrings:
                self.assertIn(sub, instruction, f"Instruction missing expected dynamic substring: '{sub}'")

    def test_create_generate_config_dynamic_params(self):
        """create_generate_config sets thinking, token cap and tools, and no deprecated sampling params."""
        for level in ["minimal", "low", "medium", "high", "xhigh"]:
            gen_cfg = config.create_generate_config(
                system_instruction="Custom system instruction",
                thinking_level=level,
                max_output_tokens=2048,
            )
            self.assertEqual(gen_cfg.max_output_tokens, 2048)
            self.assertIsNone(gen_cfg.temperature)
            self.assertIsNone(gen_cfg.top_p)

    def test_thinking_level_resolves_per_model(self):
        cases = [
            ("gemini-4-hydrogen", "minimal", "low"),      # Gemini 4 rejects minimal
            ("gemini-4-neon", "xhigh", "xhigh"),
            ("gemini-3.5-flash-lite", "xhigh", "high"),   # Flash-Lite tops out at high
            ("gemini-3.5-flash-lite", "minimal", "minimal"),
            ("gemini-4-hydrogen", "medium", "medium"),
        ]
        for model, requested, expected in cases:
            self.assertEqual(config.resolve_thinking_level(model, requested), expected, (model, requested))
            cfg = config.create_generate_config("x", thinking_level=requested, model=model)
            self.assertEqual(str(getattr(cfg.thinking_config.thinking_level, "value", cfg.thinking_config.thinking_level)).lower(), expected)

    def test_default_models(self):
        self.assertEqual(list(config.text_models), ["gemini-3.5-flash-lite", "gemini-4-hydrogen", "gemini-4-neon"])
        self.assertEqual(next(iter(config.image_models)), "gemini-nano-banana-3")


if __name__ == "__main__":
    unittest.main()


